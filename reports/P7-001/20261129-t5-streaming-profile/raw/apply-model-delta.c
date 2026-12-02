/* Reconstruct the exact frozen ONNX graph from the reference on the SD card. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static unsigned char buffer[65536];

static uint32_t word(FILE *file)
{
    unsigned char data[4];
    if (fread(data, 1, sizeof(data), file) != sizeof(data)) exit(1);
    return (uint32_t)data[0] | ((uint32_t)data[1] << 8) |
           ((uint32_t)data[2] << 16) | ((uint32_t)data[3] << 24);
}

int main(int argc, char **argv)
{
    if (argc != 4) return 2;
    FILE *source = fopen(argv[1], "rb");
    FILE *patch = fopen(argv[2], "rb");
    if (!source || !patch) return 1;
    uint32_t remaining = word(patch);
    uint32_t records = word(patch);
    if (remaining != 26342396 || records == 0 || records > 4096) return 1;
    FILE *output = fopen(argv[3], "wbx");
    if (!output) return 1;
    while (records--) {
        uint32_t offset = word(patch);
        uint32_t length = word(patch);
        if (!length || length > remaining) return 1;
        FILE *input = patch;
        if (offset != UINT32_MAX) {
            if (offset > 26342340 || length > 26342340 - offset ||
                fseek(source, (long)offset, SEEK_SET)) return 1;
            input = source;
        }
        remaining -= length;
        while (length) {
            size_t n = length < sizeof(buffer) ? length : sizeof(buffer);
            if (fread(buffer, 1, n, input) != n || fwrite(buffer, 1, n, output) != n)
                return 1;
            length -= (uint32_t)n;
        }
    }
    if (remaining || fgetc(patch) != EOF || ferror(patch)) return 1;
    int result = fclose(output);
    fclose(patch);
    fclose(source);
    return result != 0;
}
