#include <assert.h>
#include "../guest/msl_entry.h"
int main(void) {
    const char *s="// vertex float4 fake(){}\nstruct V {float4 position;};\n"
        "fragment float4 shade(V x) { return x.position; }\n"
        "/* fragment float4 position() {} */ vertex V position(uint v) { V x; {float q[2]={1,2};} return x; }";
    assert(BeerMSLFunctionType(s,"position")==1);
    assert(BeerMSLFunctionType(s,"shade")==2);
    assert(BeerMSLFunctionType(s,"fake")==0);
    assert(BeerMSLFunctionType(s,"shadeExtra")==0);
    assert(BeerMSLFunctionType("vertex V f() {} fragment V f() {}","f")==0);
    assert(BeerMSLFunctionType("kernel void k() {}","k")==0);
    assert(BeerMSLFunctionType("vertex V f() {","f")==0);
    return 0;
}
