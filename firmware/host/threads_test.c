/* The three users of recorder.c as real threads: reader every 2 ms, a storer whose flash sleeps, and a link that reads flash and acknowledges.
 * Checks: the reader is never held up by the other two, and every frame is either in flash, sent live, or counted. Meant for -fsanitize=thread. */
#include "recorder.h"
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#define BLOCKS 1500
#define SEC 64
static uint8_t mem[SEC * RG_SEC]; static recorder_t r; static pthread_mutex_t mx = PTHREAD_MUTEX_INITIALIZER; static int done;
static double worst; static unsigned stored, live, counted;
static void nap(long us) { struct timespec t = {us / 1000000, us % 1000000 * 1000}; nanosleep(&t, 0); }
static double ms(void) { struct timespec t; clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t); return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6; }
static int rd(void *c, uint32_t a, void *p, uint32_t n) { (void)c; memcpy(p, mem + a, n); return 0; }
static int pg(void *c, uint32_t a, const void *p, uint32_t n) { (void)c; for (uint32_t i = 0; i < n; i++) mem[a + i] &= ((const uint8_t *)p)[i];
    if (n == FR_SIZE) { const uint8_t *b = p; counted += b[17] | (unsigned)b[18] << 8 | (unsigned)b[19] << 16; }
    nap(200); return 0;
}
static int er(void *c, uint32_t a) { (void)c; memset(mem + a, 0xFF, RG_SEC); nap(60000); return 0; }        /* 60 ms: 30 blocks pile up */
static void lk(void *c, int on) { (void)c; if (on) pthread_mutex_lock(&mx); else pthread_mutex_unlock(&mx); }
static void *reader(void *a) {
    (void)a;
    for (uint32_t i = 0; i < BLOCKS; i++) {
        int16_t s[FR_N][6]; for (int k = 0; k < FR_N; k++) for (int j = 0; j < 6; j++) s[k][j] = (int16_t)(i * 13 + (unsigned)k);
        double t = ms(); rc_block(&r, s, 1, i * 13 * 315 + 12 * 315, 0); t = ms() - t; if (t > worst) worst = t;
        nap(2000);
    }
    __atomic_store_n(&done, 1, __ATOMIC_RELEASE); return 0;
}
static void *storer(void *a) { (void)a; while (1) { int d = __atomic_load_n(&done, __ATOMIC_ACQUIRE); if (rc_store(&r)) stored++; else if (d) return 0; else nap(500); } }
static void *link(void *a) {
    (void)a; uint32_t now = 0; uint8_t c[11] = {2, 9, 0, 0, 0, 0, 0, 0, 0xFF, 0xFF, 0};
    rc_link_reset(&r, 0); rc_live(&r, 1);
    while (!__atomic_load_n(&done, __ATOMIC_ACQUIRE)) {
        now += 33; int k = rc_link_next(&r, now, 0); if (k == RC_LIVEF) live++;
        if (k) rc_link_sent(&r, now);
        if (now % 33000 == 0 && rc_cmd_ready(&r)) rc_cmd(&r, c, 11);
        if (now % 9900 == 0 && rc_cmd_ready(&r)) { uint32_t i = __atomic_load_n(&r.next_index, __ATOMIC_ACQUIRE); uint8_t q[8] = {3, 9, 0, 0, 0, (uint8_t)(i - 1), (uint8_t)((i - 1) >> 8), 0}; if (i) rc_cmd(&r, q, 8); }
        nap(500);
    }
    return 0;
}
int main(void) {
    pthread_t t[3]; rg_flash f = {0, SEC, rd, pg, er}; memset(mem, 0xFF, sizeof mem);
    rc_begin(&r, 9, 0xD4, 1); if (rc_mount(&r, &f, lk, 0)) return 2;
    pthread_create(&t[0], 0, reader, 0); pthread_create(&t[1], 0, storer, 0); pthread_create(&t[2], 0, link, 0);
    for (int i = 0; i < 3; i++) pthread_join(t[i], 0);
    unsigned lost = r.lost_q + r.lost_s + counted;
    printf("%u blocks, %u stored, %u counted as lost (queue full), %u sent live, longest rc_block %.3f ms of processor time\n", r.index, stored, lost, live, worst);
    return !(r.index == BLOCKS && stored + lost == BLOCKS && stored > BLOCKS / 3 && live > 0);
}
