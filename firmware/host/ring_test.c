/* Cuts the power at every programmed byte, and at five points inside every erase, of a long recording, then restarts.
 * Fake NOR flash: programming only clears bits, page limit is hidden by the driver, a cut erase leaves random bits.
 * gcc -O2 -Wall -Wextra -I../core ring_test.c ../core/frame.c -o ring_test && ./ring_test [step [start]]   (add -fsanitize=address,undefined and step 37 for a memory check) */
#include "frame.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SEC 5
#define FRAMES 330
static uint8_t mem[SEC * RG_SEC]; static long budget, spent; static int dead;
static int rd(void *c, uint32_t a, void *p, uint32_t n) { (void)c; memcpy(p, mem + a, n); return 0; }
static int pg(void *c, uint32_t a, const void *p, uint32_t n) {
    (void)c;
    for (uint32_t i = 0; i < n; i++) {
        if (dead || spent == budget) {
            if (!dead) mem[a + i] &= (uint8_t)(((const uint8_t *)p)[i] | rand());   /* the byte in progress: some bits done */
            dead = 1; return -1;
        }
        spent++; mem[a + i] &= ((const uint8_t *)p)[i];
    }
    return 0;
}
static int er(void *c, uint32_t a) {
    (void)c;
    for (int k = 0; k < 5; k++) {
        if (dead || spent == budget) { dead = 1; return -1; }
        spent++;
        for (int i = 0; i < RG_SEC; i++) mem[a + i] |= (uint8_t)(rand() & rand());
    }
    memset(mem + a, 0xFF, RG_SEC); return 0;
}
static void make(uint8_t *b, uint32_t i) {
    frame_t f = {.cfg = 2, .n = FR_N, .boot_id = 77, .index = i, .tick = i * 4095, .period = 20164, .temp = -30};
    for (int k = 0; k < FR_N; k++) for (int a = 0; a < 6; a++) f.s[k][a] = (int16_t)(i * 7919u + (unsigned)k * 131u + (unsigned)a * 17u);
    fr_pack(b, &f);
}
static uint8_t seen[FRAMES * 2]; static long bad; static uint32_t last_sector, want_rel, newest;
static void cb(void *arg, uint32_t s, const uint8_t *p) {
    (void)arg; frame_t f; uint8_t q[FR_SIZE]; fr_unpack(p, &f); uint32_t i = f.index;
    make(q, i); if (i >= FRAMES * 2 || memcmp(p, q, FR_SIZE) || f.s[12][5] != (int16_t)(i * 7919u + 12 * 131u + 5 * 17u)) { bad++; return; }
    seen[i]++; if (i < want_rel) last_sector = s; if (i > newest) newest = i;
}
int main(int argc, char **argv) {
    long step = argc > 1 ? atol(argv[1]) : 1;
    rg_flash fl = {0, SEC, rd, pg, er}; ring_t r; long cuts = 0, lost = 0, total = 0;
    for (budget = argc > 2 ? atol(argv[2]) : 0;; budget += step) {
        srand((unsigned)budget); for (size_t i = 0; i < sizeof mem; i++) mem[i] = (uint8_t)rand();   /* factory junk */
        spent = dead = 0; rg_mount(&r, &fl);
        static uint8_t stored[FRAMES], freed[FRAMES], where[FRAMES]; memset(stored, 0, FRAMES); memset(freed, 0, FRAMES);
        for (uint32_t i = 0; i < FRAMES && !dead; i++) {
            uint8_t b[FR_SIZE]; make(b, i); int e = rg_append(&r, b);
            if (e == 0) { stored[i] = 1; where[i] = (uint8_t)r.head; }
            if (i % 30 == 29 && i < 200) {                       /* phone confirms all but the newest two sectors, then goes away */
                for (uint32_t s = 0; s < SEC && !dead; s++) {
                    if (s == r.head || (s + 1) % SEC == r.head) continue;
                    int any = 0;
                    for (uint32_t j = 0; j <= i; j++) if (stored[j] && !freed[j] && where[j] == s) { freed[j] = 1; any = 1; }
                    if (any) rg_release(&r, s);
                }
            }
        }
        int finished = !dead; uint32_t drops = r.dropped; dead = 0; spent = -1000000000L; long keep = budget; budget = 1000000000L;
        rg_mount(&r, &fl); memset(seen, 0, sizeof seen); newest = 0; rg_scan(&r, cb, 0);
        for (int i = 0; i < FRAMES; i++) if (stored[i] && !freed[i]) { total++; if (seen[i] != 1) lost++; }
        /* must keep recording after the restart */
        for (uint32_t s = 0; s < SEC; s++) rg_release(&r, s);
        for (uint32_t i = FRAMES; i < FRAMES + 40; i++) { uint8_t b[FR_SIZE]; make(b, i); if (rg_append(&r, b)) lost++; }
        memset(seen, 0, sizeof seen); rg_scan(&r, cb, 0);
        for (int i = FRAMES; i < FRAMES + 40; i++) if (seen[i] != 1) lost++;
        budget = keep; if (finished) { printf("uncut run dropped %u frames when the phone went away and the ring filled\n", drops); break; }
        cuts++;
    }
    printf("%ld power cuts, %ld unconfirmed stored frames checked: %ld lost, %ld corrupt accepted\n", cuts, total, lost, bad);
    return lost || bad;
}
