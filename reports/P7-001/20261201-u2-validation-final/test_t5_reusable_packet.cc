#include "job_planner.h"
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
using namespace asr::hal;
static void check(bool v,const char *m){if(!v) throw std::runtime_error(m);}
static std::vector<std::uint8_t> read_bytes(const std::string &p){std::ifstream f(p.c_str(),std::ios::binary);check(bool(f),"open input");return std::vector<std::uint8_t>((std::istreambuf_iterator<char>(f)),{});}
static void write_bytes(const std::string &p,const std::vector<std::uint8_t> &v){std::ofstream f(p.c_str(),std::ios::binary);check(bool(f),"open output");f.write(reinterpret_cast<const char*>(v.data()),static_cast<std::streamsize>(v.size()));check(bool(f),"write output");}
static void verify(const std::string &dir,const std::string &name,Projection proj,std::uint32_t k,std::uint8_t za,std::size_t tx_bytes){
    const std::vector<std::uint8_t> a=read_bytes(dir+"/"+name+".a.bin");
    const std::vector<std::uint8_t> alt_a=read_bytes(dir+"/"+name+".alt-a.bin");
    const std::vector<std::uint8_t> raw_b=read_bytes(dir+"/"+name+".b.bin");
    const std::vector<std::uint8_t> expected=read_bytes(dir+"/"+name+".expected.bin");
    const std::vector<std::uint8_t> alt_expected=read_bytes(dir+"/"+name+".alt-expected.bin");
    check(a.size()==32u*k && alt_a.size()==a.size() && raw_b.size()==static_cast<std::size_t>(k)*192,"matrix byte count");
    check(expected.size()==tx_bytes && alt_expected.size()==tx_bytes,"oracle TX size");
    std::vector<std::int8_t> b(raw_b.size()); std::memcpy(b.data(),raw_b.data(),raw_b.size());
    MatrixInputs in={32,k,192,a.data(),a.size(),b.data(),b.size(),za};
    MatrixInputs alt={32,k,192,alt_a.data(),alt_a.size(),b.data(),b.size(),static_cast<std::uint8_t>(za^0xa5)};
    const PacketTemplate packet=BuildPacketTemplate(proj,b.data(),b.size());
    check(packet.projection()==proj && packet.schedule_sha256()!=nullptr,"template projection/schedule identity");
    std::shared_ptr<ReusablePacketBuffer> slot(new ReusablePacketBuffer());
    const std::uint8_t *stable=nullptr;
    {
        const PreparedJob first(proj,in,packet,slot);
        check(first.variable_packets() && first.work_count()==24 && first.tx().size()==tx_bytes,"T5 work geometry");
        check(first.tx()==expected,"original T5 bytes differ from independent U0a packet oracle");
        stable=first.tx().data();
        bool overlap=false; try{PreparedJob bad(proj,in,packet,slot);}catch(const std::logic_error &){overlap=true;}
        check(overlap,"overlapping T5 lease was accepted");
        write_bytes(dir+"/"+name+".candidate-original.bin",first.tx());
    }
    bool exception_seen=false;
    try {
        const PreparedJob interrupted(proj,in,packet,slot);
        check(interrupted.tx()==expected,"pre-exception T5 bytes");
        throw std::runtime_error("injected local post-prepare exception");
    } catch (const std::runtime_error &) { exception_seen=true; }
    check(exception_seen,"exception injection did not execute");
    {
        const PreparedJob second(proj,alt,packet,slot);
        check(second.tx().data()==stable,"T5 slot allocation changed across lease");
        write_bytes(dir+"/"+name+".candidate-alternate.bin",second.tx());
        check(second.tx()==alt_expected,"alternating T5 A/Za bytes differ from independently overlaid oracle");
    }
    {
        const PreparedJob third(proj,in,packet,slot);
        check(third.tx().data()==stable && third.tx()==expected,"T5 slot retained stale A/Za on return");
    }
    std::cout<<"PASS "<<name<<" T5 24-work FILL/HIT bytes, independent oracle, alternating A/Za, exclusive lease\n";
}
int main(int argc,char **argv){try{check(argc==2,"fixture directory argument");std::string d=argv[1];verify(d,"p1",Projection::out,2432,114,1011904);verify(d,"p2",Projection::ffn3,640,1,266432);return 0;}catch(const std::exception &e){std::cerr<<"FAIL T5 reusable byte rebind: "<<e.what()<<"\n";return 1;}}

