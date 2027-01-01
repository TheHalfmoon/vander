/* Only guest PID 1 mounts tmpfs. No host files, device passthrough or network interface. */
#define VANDER_MODULE_COUNT 3
#define main guest_main
#include "guest.c"
#undef main
#include <grp.h>
#include <sys/prctl.h>
#include <sys/stat.h>

int main(void) {
    if (getpid()!=1) return 1;
    if (mount("proc", "/proc", "proc", MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOEXEC, NULL) ||
        mount("tmpfs", "/data", "tmpfs", MS_NOSUID|MS_NODEV|MS_NOEXEC,
              "mode=0700,uid=65534,gid=65534,size=1048576,nr_inodes=256"))
        idle();
    int listener = start_vsock(2);
    if (fcntl(listener,F_SETFL,0) || setgroups(0,NULL) ||
        setgid(65534) || setuid(65534) || prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0) ||
        chdir("/data")) idle();
    emit(2,"VOLUME_READY\n");
    struct sockaddr_vm peer = {0};
    socklen_t len = sizeof(peer);
    int fd = accept(listener,(struct sockaddr *)&peer,&len);
    if (fd<0 || peer.svm_cid!=VMADDR_CID_HOST) idle();
    close(listener);
    if (dup2(fd,0)<0 || dup2(fd,1)<0) idle();
    close(fd);
    char *argv[] = {"/usr/bin/python3","-I","-B","-S","/app/volume.py",NULL};
    char *env[] = {NULL};
    execve(argv[0],argv,env);
    idle();
}
