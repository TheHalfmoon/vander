/* Fixed offline release panel for a dedicated Xvfb screen. No external input bridge. */
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/XTest.h>
#include <png.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/resource.h>

enum { WIDTH = 580, HEIGHT = 230 };
static Display *display;
static Window window;
static GC brush;

static void block(int x, int y, int w, int h, unsigned color) {
    XSetForeground(display, brush, color);
    XFillRectangle(display, window, brush, x, y, w, h);
}

static void text(int x, int y, unsigned color, const char *value) {
    XSetForeground(display, brush, color);
    XDrawString(display, window, brush, x, y, value, (int)strlen(value));
}

static void render(const char *version) {
    block(0, 0, WIDTH, HEIGHT, 0xeaf4ef);
    block(0, 0, WIDTH, 42, 0x133f34);
    text(24, 26, 0xffffff, "VANDER   /   LINUX DESKTOP");
    text(445, 26, 0xb0f7da, "OFFLINE SESSION");
    text(24, 78, 0x133f34, "Release version");
    block(24, 94, 410, 48, 0x287961);
    block(25, 95, 408, 46, 0xffffff);
    text(42, 122, 0x133f34, version);
    block(446, 94, 110, 48, 0x167454);
    text(483, 122, 0xffffff, "Apply");
    text(24, 187, 0x285147, "Changes stay in this disposable workspace.");
    XSync(display, False);
}

static int apply(const char *version) {
    /* Only a fixed button in our own window can commit a validated version. */
    XTestFakeMotionEvent(display, 0, 500, 116, CurrentTime);
    XTestFakeButtonEvent(display, 1, True, CurrentTime);
    XTestFakeButtonEvent(display, 1, False, CurrentTime);
    XSync(display, False);
    XEvent event;
    if (!XCheckWindowEvent(display, window, ButtonPressMask, &event) ||
        event.xbutton.button != 1 || event.xbutton.x != 500 || event.xbutton.y != 116)
        return 0;
    render(version);
    return 1;
}

static int capture(void) {
    XImage *source = XGetImage(display, DefaultRootWindow(display), 0, 0,
                               WIDTH, HEIGHT, AllPlanes, ZPixmap);
    if (!source || source->red_mask != 0xff0000 || source->green_mask != 0xff00 ||
        source->blue_mask != 0xff) return 0;
    static unsigned char rgb[HEIGHT][WIDTH][3], png[1048576];
    for (int y = 0; y < HEIGHT; y++) {
        for (int x = 0; x < WIDTH; x++) {
            unsigned long pixel = XGetPixel(source, x, y);
            rgb[y][x][0] = pixel >> 16;
            rgb[y][x][1] = pixel >> 8;
            rgb[y][x][2] = pixel;
        }
    }
    XDestroyImage(source);
    png_image image = {0};
    image.version = PNG_IMAGE_VERSION;
    image.width = WIDTH;
    image.height = HEIGHT;
    image.format = PNG_FORMAT_RGB;
    png_alloc_size_t size = sizeof png;
    if (!png_image_write_to_memory(&image, png, &size, 0, rgb, 0, NULL)) return 0;
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage)) return 0;
    long cpu = (usage.ru_utime.tv_sec + usage.ru_stime.tv_sec)*1000000L
             + usage.ru_utime.tv_usec + usage.ru_stime.tv_usec;
    printf("PNG %lu %ld %ld\n", (unsigned long)size, cpu, usage.ru_maxrss);
    return fwrite(png, 1, size, stdout) == size;
}

int main(int argc, char **argv) {
    struct stat ns;
    if (argc != 2 || stat("/proc/self/ns/net", &ns) ||
        ns.st_ino == strtoull(argv[1], NULL, 10) ||
        !getenv("DISPLAY") || strcmp(getenv("DISPLAY"), ":44")) return 1;
    display = XOpenDisplay(":44");
    if (!display || DisplayWidth(display, 0) != WIDTH ||
        DisplayHeight(display, 0) != HEIGHT || DefaultDepth(display, 0) != 24) return 2;
    window = XCreateSimpleWindow(display, DefaultRootWindow(display), 0, 0,
                                  WIDTH, HEIGHT, 0, 0, 0xffffff);
    brush = XCreateGC(display, window, 0, NULL);
    XSelectInput(display, window, ButtonPressMask);
    XMapRaised(display, window);
    render("v1");
    puts("READY");
    fflush(stdout);
    char command[32];
    while (fgets(command, sizeof command, stdin)) {
        if (!strcmp(command, "FRAME\n")) {
            if (!capture()) return 3;
        } else {
            const char *allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-";
            if (strncmp(command, "SET ", 4)) return 4;
            size_t n = strspn(command+4, allowed);
            if (n < 1 || n > 20 || strcmp(command+4+n, "\n")) return 4;
            command[4+n] = 0;
            if (!apply(command+4)) return 5;
            puts("OK");
        }
        if (fflush(stdout)) return 6;
    }
    XFreeGC(display, brush);
    XDestroyWindow(display, window);
    XCloseDisplay(display);
    return 0;
}
