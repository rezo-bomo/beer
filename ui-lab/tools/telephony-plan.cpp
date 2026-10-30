// SPDX-License-Identifier: AGPL-3.0-or-later
// Read-only plan using InfernoFSPatcher's existing non-rendering compatibility patch.
// The included upstream source retains its original copyright and license notice.
#define main inferno_original_main
#include "/home/rezo_bomo/beer/src/InfernoFSPatcher/src/main.cpp"
#undef main
int main(int argc,char **argv) {
    if(argc!=2)return 2;
    try {
        const CacheAnalyser analyser(argv[1]);
        Patcher patcher;
        Assembler assembler(patcher);
        LibTelephonyUtilDynamicPatches(analyser,assembler,patcher).apply();
        std::cout<<std::hex<<std::showbase;
        patcher.print_changes(); // No revert or flush: the input is read-only.
        return 0;
    } catch(const std::exception &error) {
        std::cerr<<error.what()<<'\n';return 1;
    }
}
