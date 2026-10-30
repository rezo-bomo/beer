// Read-only inspection tool using InfernoFSPatcher's AGPL-3.0-or-later analyser.
#include "analyser.hpp"
#include <iostream>
#include <iomanip>
int main(int argc,char**argv){try {if(argc<3)return 2;CacheAnalyser a(argv[1]);auto i=argv[2][0]=='/'?a.find_image(ImageMatch(argv[2])):a.find_image(FrameworkMatch(argv[2]));std::vector<std::pair<std::string,std::uint64_t>> s(i.symbols.begin(),i.symbols.end());std::sort(s.begin(),s.end());for(auto &p:s){auto [off,e]=a.find_entry_from_vm_addr(p.second);std::cout<<std::hex<<p.second<<' '<<off<<' '<<p.first<<'\n';}return 0;}catch(std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
