"""Build a diskless trusted Linux desktop from local Ubuntu package files."""
from pathlib import Path
import re
import stat
import subprocess

from lab import smoke
from supply.dev_modules import PINS, module_files


INIT = r"""
#define VANDER_MODULE_COUNT 3
#define main lab_main
#include "guest.c"
#undef main
#include <X11/Xlib.h>
#include <grp.h>
#include <stdlib.h>
#include <sched.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/wait.h>

int main(void) {
    if (getpid()!=1) return 1;
    if (mount("proc","/proc","proc",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOEXEC,NULL)) idle();
    int listener=start_vsock(2);
    struct stat ns;
    if (stat("/proc/self/ns/net",&ns) || unshare(CLONE_NEWNET)) idle();
    if (fcntl(listener,F_SETFD,FD_CLOEXEC) ||
        fcntl(listener,F_SETFL,0) || setgroups(0,NULL) ||
        setgid(65534) || setuid(65534) || prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)) idle();
    pid_t x=fork();
    if (x<0) idle();
    if (!x) {
        execl("/usr/bin/Xvfb","Xvfb",":44","-screen","0","580x230x24",
              "-nolisten","tcp","-noreset","-extension","GLX",NULL);
        _exit(1);
    }
    Display *d=NULL;
    for (int i=0;i<200 && !(d=XOpenDisplay(":44"));i++) usleep(20000);
    if (!d) idle();
    XCloseDisplay(d);
    fprintf(stderr,"DESKTOP_READY\n");
    struct sockaddr_vm peer={0};
    socklen_t len=sizeof(peer);
    int fd=accept(listener,(struct sockaddr *)&peer,&len);
    if (fd<0 || peer.svm_cid!=VMADDR_CID_HOST) idle();
    close(listener);
    if (fork()==0) {
        if (dup2(fd,0)<0 || dup2(fd,1)<0) _exit(1);
        close(fd);
        setenv("DISPLAY",":44",1);
        char id[32];
        snprintf(id,sizeof(id),"%lu",ns.st_ino);
        execl("/panel","panel",id,NULL);
        _exit(1);
    }
    close(fd);
    while (wait(NULL)>0) {}
    idle();
}
"""


def build(assets, root):
    smoke.stage(assets / "firecracker", root / "firecracker",
                smoke.LOCK["members"]["firecracker-v1.19.0-x86_64"], executable=True)
    smoke.stage(assets / "vmlinux", root / "kernel", smoke.ELF_PIN)
    env = dict(PATH="/usr/bin:/bin", LANG="C")
    gcc = ["/usr/bin/gcc", "-Os", "-Wall", "-Wextra", "-Werror"]
    subprocess.run([*gcc, "-I", smoke.ROOT, "-x", "c", "-", "-o", root/"init", "-lX11"],
                   input=INIT.encode(), env=env, check=True, timeout=10)
    subprocess.run([*gcc, Path(__file__).with_name("desktop.c"), "-o", root/"panel",
                    "-lX11", "-lXtst", "-lpng"], env=env, check=True, timeout=10)
    files = {"init": root/"init", "panel": root/"panel", "bin/sh": Path("/bin/dash"),
             "usr/bin/xkbcomp": Path("/usr/bin/xkbcomp"), "usr/bin/Xvfb": Path("/usr/bin/Xvfb")}
    for binary in list(files.values()):
        deps = subprocess.check_output(["/usr/bin/ldd", binary], env=env, text=True, timeout=5)
        for dep in re.findall(r"(/[^ \n]+) \(0x", deps):
            files[dep[1:]] = Path(dep)
    xkb = Path("/usr/share/X11/xkb")
    for path in sorted(xkb.rglob("*")):
        if path.is_file() and path.resolve().is_relative_to(xkb.resolve()):
            files[str(path)[1:]] = path
    with (root/"initrd").open("xb") as out:
        directories = set()

        def entry(name, mode, data=b"", major=0, minor=0):
            parent = str(Path(name).parent)
            if parent != "." and parent not in directories:
                entry(parent, stat.S_IFDIR | 0o755)
            if stat.S_ISDIR(mode):
                directories.add(name)
            key = name.encode("ascii") + b"\0"
            fields = (out.tell()+1, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(key), 0)
            out.write(b"070701" + "".join(f"{v:08x}" for v in fields).encode() + key)
            out.write(bytes(-out.tell() % 4))
            out.write(data)
            out.write(bytes(-out.tell() % 4))

        for name in ("tmp", "tmp/.X11-unix", "var/lib/xkb"):
            entry(name, stat.S_IFDIR | 0o1777)
        entry("proc", stat.S_IFDIR | 0o555)
        for name, major, minor in (("console", 5, 1), ("null", 1, 3), ("urandom", 1, 9)):
            entry("dev/"+name, stat.S_IFCHR | 0o666, major=major, minor=minor)
        for i, module in enumerate(module_files(assets/"modules")):
            dest = root/f"{i}.ko"
            smoke.stage(module, dest, PINS[module.name])
            entry(dest.name, stat.S_IFREG | 0o400, dest.read_bytes())
        for name, path in files.items():
            entry(name, stat.S_IFREG | 0o555, path.read_bytes())
        entry("TRAILER!!!", 0)
        out.write(bytes(-out.tell() % 512))
