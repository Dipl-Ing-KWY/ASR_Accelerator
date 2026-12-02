#include "job_planner.h"
#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>
using namespace asr::hal;
static void check(bool ok, const char* msg) { if (!ok) throw std::runtime_error(msg); }
static std::vector<std::uint8_t> reference(const std::vector<std::uint8_t>& a,
  const std::vector<std::int8_t>& b, std::uint8_t za) {
  std::vector<std::uint8_t> out(72, 0); out[0] = za;
  for (std::size_t r=0; r<3; ++r) {
    for (std::size_t k=0; k<5; ++k) out[8+r*8+k]=a[r*5+k];
    for (std::size_t k=5; k<8; ++k) out[8+r*8+k]=za;
  }
  for (std::size_t r=3; r<4; ++r) for (std::size_t k=0; k<8; ++k) out[8+r*8+k]=za;
  for (std::size_t k=0; k<5; ++k) for (std::size_t c=0; c<3; ++c)
    out[40+k*4+c]=static_cast<std::uint8_t>(b[k*3+c]);
  return out;
}
int main() { try {
  std::vector<std::uint8_t> a(15); std::vector<std::int8_t> b(15);
  for (std::size_t i=0;i<15;++i) { a[i]=static_cast<std::uint8_t>(i*13+3); b[i]=static_cast<std::int8_t>(i*7-50); }
  MatrixInputs input={3,5,3,a.data(),a.size(),b.data(),b.size(),0xA7};
  auto templ=BuildPacketTemplate(Projection::out,b.data(),b.size());
  auto slot=std::make_shared<ReusablePacketBuffer>();
  { PreparedJob job(Projection::out,input,templ,slot); check(job.tx()==reference(a,b,input.za),"first A/K/M padded packet differs from independent byte oracle"); }
  for (std::size_t i=0;i<15;++i) a[i]^=0x5a;
  input.a=a.data(); input.za=0x31;
  { PreparedJob job(Projection::out,input,templ,slot); check(job.tx()==reference(a,b,input.za),"reused A/K/M padded packet differs from independent byte oracle"); }
  std::cout << "PASS synthetic M=3,K=5,N=3 simultaneous M/K tails, alternate A/Za exact packet oracle\n";
  return 0;
 } catch(const std::exception& e) { std::cerr << "FAIL tail oracle: " << e.what() << '\n'; return 1; } }
