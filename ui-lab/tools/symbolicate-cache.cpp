// Read-only analysis using InfernoFSPatcher's AGPL-3.0-or-later cache analyser.
#include "analyser.hpp"
#include <iostream>
#include <map>
int main(int argc,char**argv){try{CacheAnalyser a(argv[1]);std::map<std::string,std::map<uint64_t,std::string>> maps;uint64_t address;while(std::cin>>std::hex>>address){const DyldCacheHeader::Image *owner=nullptr;for(auto &i:a.main_cache().second.images)if(i.base<=address&&(!owner||i.base>owner->base))owner=&i;if(!owner)continue;auto &symbols=maps[owner->path];if(symbols.empty()){auto im=a.find_image(ImageMatch(owner->path));for(auto &s:im.symbols)symbols.emplace(s.second,s.first);}auto it=symbols.upper_bound(address);if(it==symbols.begin())continue;--it;std::cout<<std::hex<<address<<" "<<owner->path<<" "<<it->second<<"+0x"<<address-it->first<<"\n";}return 0;}catch(std::exception&e){std::cerr<<e.what()<<"\n";return 1;}}
