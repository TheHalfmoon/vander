/* Trusted x86-64 qualification init. No prompt, disk, networking or subprocesses. */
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
    snprintf(line, sizeof(line), "VANDER_READY %s\n", nonce);
    emit(fd, line);
    for (unsigned i = 1; i <= 180; i++) {
        struct timespec delay = {.tv_sec = 0, .tv_nsec = 250000000};
        while (nanosleep(&delay, &delay) != 0)
            if (errno != EINTR) idle();
        snprintf(line, sizeof(line), "VANDER_TICK %s %u\n", nonce, i);
        emit(fd, line);
    }
    idle();
}
