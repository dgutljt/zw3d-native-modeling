// Reopen one flat assembly. All leaf references resolve within this fresh pack.
#define EXCHANGE_REOPEN
#define BUILD_STAGES
#include "assemble.inc"
static int task(){
    if(snprintf(root,sizeof root,"%s\\pack",work)>=(int)sizeof root)return 1;
#ifdef FIT_SERIES
    return buildDrafts();
#else
    if(sizeof(plans)/sizeof(plans[0])!=1)return 1;
    CHECK(createSet(plans[0],0));
    CHECK(assembly(plans[0].name,1));
    return 0;
#endif
}
