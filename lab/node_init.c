/* Development-only guest PID 1. The signed catalog supplies both argv arrays. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <grp.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <unistd.h>
#include <approved.h>

static _Noreturn void stop(const char *step) {
    dprintf(2, "CATALOG_FAILED %s\n", step);
    for (;;) pause();
}

static void score(const char *label, char *const args[]) {
    int pipefd[2], status;
    if (pipe2(pipefd, O_CLOEXEC)) stop("pipe");
    pid_t child = fork();
    if (child < 0) stop("fork");
    if (!child) {
        if (dup2(pipefd[1], STDOUT_FILENO) != STDOUT_FILENO ||
            setgroups(0, NULL) || setgid(65534) || setuid(65534) ||
            prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) || chdir("/app")) _exit(125);
        char *env[] = {NULL};
        execve(args[0], args, env);
        _exit(126);
    }
    close(pipefd[1]);
    char result[16] = {0};
    size_t used = 0;
    while (used < sizeof result) {
        ssize_t n = read(pipefd[0], result+used, sizeof result-used);
        if (n < 0) stop("output");
        if (!n) break;
        used += (size_t)n;
    }
    if (used != 3 || result[2] != '\n' || strspn(result, "0123456789") != 2 ||
        waitpid(child, &status, 0) != child ||
        !WIFEXITED(status) || WEXITSTATUS(status)) stop(label);
    close(pipefd[0]);
    dprintf(1, "CATALOG_RESULT %s %s", label, result);
}

int main(void) {
    if (getpid() != 1) return 1;
    if (mount("proc", "/proc", "proc", MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL))
        stop("proc");
    umask(0);
    if (mknod("/dev/null", S_IFCHR | 0666, makedev(1, 3)) ||
        mknod("/dev/urandom", S_IFCHR | 0444, makedev(1, 9))) stop("devices");
    int in = open("/dev/null", O_RDONLY);
    if (in < 0 || dup2(in, 0) != 0) stop("stdin");
    close(in);
    FILE *fp = fopen("/proc/cmdline", "re");
    char line[4096], nonce[33];
    if (!fp || !fgets(line, sizeof line, fp)) stop("cmdline");
    fclose(fp);
    char *key = strstr(line, "vander.nonce=");
    if (!key || sscanf(key, "vander.nonce=%32[0-9a-f]", nonce) != 1 ||
        strlen(nonce) != 32) stop("nonce");
    score("node", node);
    score("python3", python3);
    dprintf(1, "VANDER_READY %s\n", nonce);
    for (;;) pause();
}
