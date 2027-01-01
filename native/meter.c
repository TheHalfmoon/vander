/* No heap, no shared state. Caller owns stdin/stdout. One bounded request at a time. */
#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>

int main(void) {
    puts("ready");
    if (fflush(stdout)) return 1;
    int kind;
    while ((kind = getchar()) != EOF) {
        if (kind != 'm') return 2;
        uint32_t charges[128];
        size_t n = 0;
        int c;
        while ((c = getchar()) != '\n') {
            if (c < 'a' || c > 'p' || n == 128) return 2;
            uint32_t x = (uint32_t)(c - 'a');
            charges[n++] = x * 25600000u + (x + 1u) * 32768000u;
        }
        if (!n) return 2;
        for (size_t i = 0; i < n; ++i)
            if (printf("%s%" PRIu32, i ? " " : "", charges[i]) < 0) return 1;
        if (putchar('\n') == EOF || fflush(stdout)) return 1;
    }
    return ferror(stdin) ? 1 : 0;
}
