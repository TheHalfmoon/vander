/* Little-endian x86-64 benchmark pipes only. Keep products below 2^64. */
#include <stdint.h>
#include <stdio.h>

int main(void) {
    uint64_t pair[2];
    for (;;) {
        size_t n = fread(pair, 1, sizeof pair, stdin);
        if (!n && feof(stdin)) return 0;
        if (n != sizeof pair || pair[0] > 10000000000ULL ||
            pair[1] > 100000000000000ULL) return 1;
        uint64_t units = pair[0] * 25600000 + pair[1] * 8000;
        if (fwrite(&units, 1, sizeof units, stdout) != sizeof units ||
            fflush(stdout)) return 2;
    }
}
