/* Trusted x86-64 qualification init. No prompt, disk, IP network or subprocesses. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

static _Noreturn void idle(void) {
    /* PID 1 must not exit. The host owns teardown. */
    for (;;) pause();
}

static void emit(int fd, const char *line) {
    size_t left = strlen(line);
    while (left) {
        ssize_t n = write(fd, line, left);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) idle();
        left -= (size_t)n;
        line += n;
    }
}

static const char *parse_nonce(char *cmdline) {
    const char prefix[] = "vander.nonce=";
    const char *found = NULL;
    for (char *arg = strtok(cmdline, " \t\r\n"); arg; arg = strtok(NULL, " \t\r\n")) {
        if (strncmp(arg, prefix, sizeof(prefix) - 1)) continue;
        arg += sizeof(prefix) - 1;
        if (found || strlen(arg) != 32 || strspn(arg, "0123456789abcdef") != 32)
            return NULL;
        found = arg;
    }
    return found;
}

#ifdef VANDER_MODULE_COUNT
#include <poll.h>
#include <stdint.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <linux/vm_sockets.h>

static int start_vsock(int serial) {
    char message[96];
    for (int i = 0; i < VANDER_MODULE_COUNT; ++i) {
        char path[32];
        snprintf(path, sizeof(path), "/%d.ko", i);
        int module = open(path, O_RDONLY | O_NOFOLLOW);
        if (module < 0 || syscall(SYS_finit_module, module, "", 0) < 0) {
            snprintf(message, sizeof(message), "VANDER_ERROR module %d %d\n", i, errno);
            emit(serial, message);
            idle();
        }
        close(module);
    }
    int listener = socket(AF_VSOCK, SOCK_STREAM | SOCK_NONBLOCK, 0);
    struct sockaddr_vm addr = {.svm_family = AF_VSOCK, .svm_port = 5210,
                               .svm_cid = VMADDR_CID_ANY};
    if (listener < 0 || bind(listener, (struct sockaddr *)&addr, sizeof(addr)) < 0 ||
        listen(listener, 4) < 0) {
        snprintf(message, sizeof(message), "VANDER_ERROR vsock %d\n", errno);
        emit(serial, message);
        idle();
    }
    return listener;
}

static int64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) idle();
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

#ifdef VANDER_WORKLOAD
/* Fixed signed little-endian i32 file in the private guest initramfs.
 * No peer-provided paths. The file is unlinked before any bytes are written. */
struct summary {
    int sum, count, min, max;
    unsigned sequence;
};

static int summarize(const char *body, int count, struct summary *result) {
    int file = open("/input.i32", O_RDWR | O_NOFOLLOW | O_CREAT | O_EXCL, 0600);
    if (file < 0) return 0;
    ssize_t size = 4 * count;
    int32_t values[256];
    int ok = unlink("/input.i32") == 0 && write(file, body, size) == size &&
             pread(file, values, size, 0) == size;
    close(file);
    if (!ok || result->sequence == UINT32_MAX) return 0;
    struct summary next = {.count = count, .min = 1000000, .max = -1000000,
                           .sequence = result->sequence + 1};
    for (int i = 0; i < count; ++i) {
        int x = values[i];
        if (x < -1000000 || x > 1000000) return 0;
        next.sum += x; /* At most 256,000,000 in absolute value. */
        if (x < next.min) next.min = x;
        if (x > next.max) next.max = x;
    }
    *result = next;
    return 1;
}

/* One frame per connection. Return -1 on rejection, 0 for more input. */
static int answer(char *frame, size_t used) {
    static struct summary last;
    if (used < 4) return 0;
    if (!memcmp(frame, "PING", 4)) {
        if (used < 70) return 0;
        if (used != 70 || frame[4] != ' ' || frame[69] != '\n') return -1;
        for (size_t i = 5; i < 69; ++i) {
            char c = frame[i];
            if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')) return -1;
        }
        frame[1] = 'O';
        return 70;
    }
    if (!memcmp(frame, "DATA", 4)) {
        if (used < 6) return 0;
        unsigned count = (unsigned char)frame[4] + 256u * (unsigned char)frame[5];
        if (count < 1 || count > 256) return -1;
        size_t expected = 6 + 4 * count;
        if (used < expected) return 0;
        if (used != expected || !summarize(frame + 6, count, &last)) return -1;
    } else if (memcmp(frame, "LAST", 4) || used != 4 || !last.sequence) {
        return -1;
    }
    int n = snprintf(frame, 96, "RESULT %d %d %d %d %u\n",
                     last.sum, last.count, last.min, last.max, last.sequence);
    return n > 0 && n < 96 ? n : -1;
}
#endif

/* Service one bounded exchange across tick boundaries without blocking serial. */
static void serve_tick(int listener) {
    static int peer = -1;
    static int64_t expires;
#ifdef VANDER_WORKLOAD
    static char frame[6 + 4 * 256 + 1]; /* Extra byte detects overlong input. */
    static size_t reply;
#else
    static char frame[70]; /* PING + space + 64 hex digits + LF */
#endif
    static size_t used, sent;
    int64_t end = now_ns() + 50000000;
    for (;;) {
        int64_t now = now_ns();
        if (peer >= 0 && now >= expires) {
            close(peer);
            peer = -1;
        }
        if (now >= end) return;
        int64_t until = peer >= 0 && expires < end ? expires : end;
        struct timespec wait = {.tv_nsec = until - now};
        struct pollfd pfd = {.fd = peer < 0 ? listener : peer,
#ifdef VANDER_WORKLOAD
                             .events = peer >= 0 && reply ? POLLOUT : POLLIN};
#else
                             .events = peer >= 0 && used == sizeof(frame) ? POLLOUT : POLLIN};
#endif
        int ready = ppoll(&pfd, 1, &wait, NULL);
        if (ready < 0 && errno == EINTR) continue;
        if (ready < 0) idle();
        if (!ready) continue;
        if (peer < 0) {
            struct sockaddr_vm addr = {0};
            socklen_t length = sizeof(addr);
            peer = accept4(listener, (struct sockaddr *)&addr, &length, SOCK_NONBLOCK);
            if (peer < 0) continue;
            if (length != sizeof(addr) || addr.svm_family != AF_VSOCK ||
                addr.svm_cid != VMADDR_CID_HOST) goto drop;
            expires = now_ns() + 1000000000;
            used = sent = 0;
#ifdef VANDER_WORKLOAD
            reply = 0;
#endif
            continue;
        }
        if (now_ns() >= expires) goto drop;
#ifdef VANDER_WORKLOAD
        if (!reply) {
#else
        if (used < sizeof(frame)) {
#endif
            ssize_t n = recv(peer, frame + used, sizeof(frame) - used, MSG_DONTWAIT);
            if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (n <= 0) goto drop;
            used += (size_t)n;
#ifdef VANDER_WORKLOAD
            int length = answer(frame, used);
            if (length < 0) goto drop;
            if (!length) continue;
            reply = (size_t)length;
#else
            if (memchr(frame, '\n', used < sizeof(frame) ? used : used - 1)) goto drop;
            if (used < sizeof(frame)) continue;
            if (memcmp(frame, "PING ", 5) || frame[69] != '\n') goto drop;
            for (size_t i = 5; i < 69; ++i) {
                char c = frame[i];
                if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')) goto drop;
            }
            frame[1] = 'O';
#endif
        }
#ifndef VANDER_WORKLOAD
        const size_t reply = sizeof(frame);
#endif
        ssize_t n = send(peer, frame + sent, reply - sent, MSG_NOSIGNAL | MSG_DONTWAIT);
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
        if (n > 0) {
            sent += (size_t)n;
            if (sent < reply) continue;
        }
    drop:
        close(peer);
        peer = -1;
    }
}
#endif

int main(void) {
    if (getpid() != 1) return 1;
    int fd = open("/dev/ttyS0", O_WRONLY | O_NOCTTY);
    if (fd < 0) fd = open("/dev/console", O_WRONLY | O_NOCTTY);
    if (fd < 0) idle();
    struct termios tty;
    if (!tcgetattr(fd, &tty)) {
        tty.c_oflag &= ~OPOST;
        tcsetattr(fd, TCSANOW, &tty);
    }
    if (mount("proc", "/proc", "proc", MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL)) {
        emit(fd, "VANDER_ERROR proc\n");
        idle();
    }
    char cmdline[4096];
    FILE *fp = fopen("/proc/cmdline", "r");
    if (!fp || !fgets(cmdline, sizeof(cmdline), fp) || !strchr(cmdline, '\n')) {
        emit(fd, "VANDER_ERROR cmdline\n");
        idle();
    }
    fclose(fp);
    const char *nonce = parse_nonce(cmdline);
    if (!nonce) {
        emit(fd, "VANDER_ERROR nonce\n");
        idle();
    }
    char line[96];
#ifdef VANDER_MODULE_COUNT
    int listener = start_vsock(fd);
#endif
    snprintf(line, sizeof(line), "VANDER_READY %s\n", nonce);
    emit(fd, line);
    for (unsigned i = 1; i <= 900; i++) {
#ifdef VANDER_MODULE_COUNT
        serve_tick(listener);
#else
        struct timespec delay = {.tv_sec = 0, .tv_nsec = 50000000};
        while (nanosleep(&delay, &delay) != 0)
            if (errno != EINTR) idle();
#endif
        snprintf(line, sizeof(line), "VANDER_TICK %s %u\n", nonce, i);
        emit(fd, line);
    }
#ifdef VANDER_MODULE_COUNT
    close(listener);
#endif
    idle();
}
