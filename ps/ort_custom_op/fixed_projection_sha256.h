#ifndef ASR_FIXED_PROJECTION_SHA256_H
#define ASR_FIXED_PROJECTION_SHA256_H

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace asr {
namespace fixed {
inline std::string Sha256Hex(const std::uint8_t *data, std::size_t size) {
    static const std::uint32_t k[64] = {
        0x428a2f98U,0x71374491U,0xb5c0fbcfU,0xe9b5dba5U,0x3956c25bU,0x59f111f1U,0x923f82a4U,0xab1c5ed5U,
        0xd807aa98U,0x12835b01U,0x243185beU,0x550c7dc3U,0x72be5d74U,0x80deb1feU,0x9bdc06a7U,0xc19bf174U,
        0xe49b69c1U,0xefbe4786U,0x0fc19dc6U,0x240ca1ccU,0x2de92c6fU,0x4a7484aaU,0x5cb0a9dcU,0x76f988daU,
        0x983e5152U,0xa831c66dU,0xb00327c8U,0xbf597fc7U,0xc6e00bf3U,0xd5a79147U,0x06ca6351U,0x14292967U,
        0x27b70a85U,0x2e1b2138U,0x4d2c6dfcU,0x53380d13U,0x650a7354U,0x766a0abbU,0x81c2c92eU,0x92722c85U,
        0xa2bfe8a1U,0xa81a664bU,0xc24b8b70U,0xc76c51a3U,0xd192e819U,0xd6990624U,0xf40e3585U,0x106aa070U,
        0x19a4c116U,0x1e376c08U,0x2748774cU,0x34b0bcb5U,0x391c0cb3U,0x4ed8aa4aU,0x5b9cca4fU,0x682e6ff3U,
        0x748f82eeU,0x78a5636fU,0x84c87814U,0x8cc70208U,0x90befffaU,0xa4506cebU,0xbef9a3f7U,0xc67178f2U};
    std::uint32_t h[8] = {0x6a09e667U,0xbb67ae85U,0x3c6ef372U,0xa54ff53aU,
                          0x510e527fU,0x9b05688cU,0x1f83d9abU,0x5be0cd19U};
    const std::uint64_t bit_count = static_cast<std::uint64_t>(size) * 8U;
    const std::size_t padded = ((size + 9U + 63U) / 64U) * 64U;
    std::vector<std::uint8_t> message(padded, 0);
    if (size) std::memcpy(message.data(), data, size);
    message[size] = 0x80U;
    for (unsigned i = 0; i < 8; ++i)
        message[padded - 1U - i] = static_cast<std::uint8_t>(bit_count >> (8U * i));
    const auto rotr = [](std::uint32_t value, unsigned shift) {
        return (value >> shift) | (value << (32U - shift));
    };
    for (std::size_t offset = 0; offset < padded; offset += 64U) {
        std::uint32_t w[64];
        for (unsigned i = 0; i < 16; ++i) {
            const std::size_t p = offset + 4U * i;
            w[i] = (static_cast<std::uint32_t>(message[p]) << 24) |
                   (static_cast<std::uint32_t>(message[p + 1]) << 16) |
                   (static_cast<std::uint32_t>(message[p + 2]) << 8) | message[p + 3];
        }
        for (unsigned i = 16; i < 64; ++i) {
            const std::uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
            const std::uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        std::uint32_t a=h[0], b=h[1], c=h[2], d=h[3], e=h[4], f=h[5], g=h[6], x=h[7];
        for (unsigned i = 0; i < 64; ++i) {
            const std::uint32_t s1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
            const std::uint32_t ch = (e & f) ^ (~e & g);
            const std::uint32_t t1 = x + s1 + ch + k[i] + w[i];
            const std::uint32_t s0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
            const std::uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
            const std::uint32_t t2 = s0 + maj;
            x=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
        }
        h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=x;
    }
    static const char digits[] = "0123456789abcdef";
    std::string result(64, '0');
    for (unsigned i = 0; i < 8; ++i) for (unsigned j = 0; j < 4; ++j) {
        const std::uint8_t byte = static_cast<std::uint8_t>(h[i] >> (24U - 8U*j));
        result[8U*i+2U*j] = digits[byte >> 4];
        result[8U*i+2U*j+1] = digits[byte & 15U];
    }
    return result;
}
} // namespace fixed
} // namespace asr

#endif
