/*
 * 撞名批次·乙样本（clash_b / 同名牌乙）。
 * 与 clash_a 在运行时动态抽出同一个关键点字符串 COMMON-GATE。
 * 本样本先抽独有串 B-LOCAL-TRACE，最后才抽撞名串，
 * 因此在全局唯一作用域下，COMMON-GATE 是批次内「后抽出的同名」，
 * 必须被拒绝/改写为失败行，不得与 clash_a 的成功行并存。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* "CLASH-B::shared-batch-proof" XOR 0x61 */
static const unsigned char ENC[] = {
    0x22, 0x2d, 0x20, 0x32, 0x29, 0x4c, 0x23, 0x5b, 0x5b, 0x12,
    0x09, 0x00, 0x13, 0x04, 0x05, 0x4c, 0x03, 0x00, 0x15, 0x02,
    0x09, 0x4c, 0x11, 0x13, 0x0e, 0x0e, 0x07
};

/* "B-LOCAL-TRACE" XOR 0x61 —— 乙独有（先抽） */
static const unsigned char KP_LOCAL[] = {
    0x23, 0x4c, 0x2d, 0x2e, 0x22, 0x20, 0x2d, 0x4c, 0x35, 0x33, 0x20, 0x22, 0x24
};
/* "COMMON-GATE" XOR 0x61 —— 与 clash_a 撞名（乙后抽出） */
static const unsigned char KP_COMMON[] = {
    0x22, 0x2e, 0x2c, 0x2c, 0x2e, 0x2f, 0x4c, 0x26, 0x20, 0x35, 0x24
};

static void xor_copy(const unsigned char *enc, size_t n, unsigned char *out) {
    for (size_t i = 0; i < n; i++) out[i] = (unsigned char)(enc[i] ^ 0x61);
    out[n] = 0;
}

static void dump_trace(const char *stage, const unsigned char *buf, size_t n) {
    const char *path = getenv("FOGLOAD_TRACE");
    if (!path || !getenv("FOGLOAD_DUMP")) return;
    FILE *f = fopen(path, "a");
    if (!f) return;
    fprintf(f, "EVENT stage=%s len=%zu\n", stage, n);
    fputs("HEX ", f);
    for (size_t i = 0; i < n; i++) fprintf(f, "%02x", buf[i]);
    fputc('\n', f);
    fclose(f);
}

static void emit_keypoint(FILE *f, const unsigned char *enc, size_t n) {
    unsigned char k[64];
    xor_copy(enc, n, k);
    fputs("KEYPOINT ", f);
    fputs((const char *)k, f);
    fputc('\n', f);
}

int main(void) {
    unsigned char plain[sizeof(ENC) + 1];
    dump_trace("enter_main", ENC, sizeof(ENC));
    xor_copy(ENC, sizeof(ENC), plain);
    dump_trace("xor_decode", plain, sizeof(ENC));

    const char *path = getenv("FOGLOAD_TRACE");
    if (path && getenv("FOGLOAD_DUMP")) {
        FILE *f = fopen(path, "a");
        if (f) {
            fputs("PAYLOAD ", f);
            fputs((const char *)plain, f);
            fputc('\n', f);
            /* 先抽本样本独有串，最后抽撞名串（批次内后抽出） */
            emit_keypoint(f, KP_LOCAL, sizeof(KP_LOCAL));
            emit_keypoint(f, KP_COMMON, sizeof(KP_COMMON));
            fclose(f);
        }
    }
    puts("sample_clash_b:done");
    return 0;
}
