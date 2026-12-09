/*
 * 撞名批次·甲样本（clash_a / 同名牌甲）。
 * 与 clash_b 在运行时动态抽出同一个关键点字符串 COMMON-GATE，
 * 用于跨样本同名作用域对拍：样本内隔离下两条成功行并存，
 * 全局唯一下后抽出的同名行必须拒绝。
 * 关键点不明文写成 C 字符串字面量，静态扫读拿不到。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* "CLASH-A::shared-batch-proof" XOR 0x33 */
static const unsigned char ENC[] = {
    0x70, 0x7f, 0x72, 0x60, 0x7b, 0x1e, 0x72, 0x09, 0x09, 0x40,
    0x5b, 0x52, 0x41, 0x56, 0x57, 0x1e, 0x51, 0x52, 0x47, 0x50,
    0x5b, 0x1e, 0x43, 0x41, 0x5c, 0x5c, 0x55
};

/* "COMMON-GATE" XOR 0x33 —— 与 clash_b 撞名（甲先抽出） */
static const unsigned char KP_COMMON[] = {
    0x70, 0x7c, 0x7e, 0x7e, 0x7c, 0x7d, 0x1e, 0x74, 0x72, 0x67, 0x76
};
/* "A-LOCAL-TRACE" XOR 0x33 —— 甲独有 */
static const unsigned char KP_LOCAL[] = {
    0x72, 0x1e, 0x7f, 0x7c, 0x70, 0x72, 0x7f, 0x1e, 0x67, 0x61, 0x72, 0x70, 0x76
};

static void xor_copy(const unsigned char *enc, size_t n, unsigned char *out) {
    for (size_t i = 0; i < n; i++) out[i] = (unsigned char)(enc[i] ^ 0x33);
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
            /* 先抽出撞名串 COMMON-GATE，再抽出本样本独有串 */
            emit_keypoint(f, KP_COMMON, sizeof(KP_COMMON));
            emit_keypoint(f, KP_LOCAL, sizeof(KP_LOCAL));
            fclose(f);
        }
    }
    puts("sample_clash_a:done");
    return 0;
}
