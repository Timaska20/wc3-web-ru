#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "common/stb_slk.h"
#include "games/warcraft-3/game/g_unit_skin_path.h"
static uint32_t id(const char *s) { uint32_t v=0; memcpy(&v, s, 4); return v; }
static void require(bool v, const char *msg) { if (!v) { fprintf(stderr,"FAIL: %s\n",msg); exit(1); } }
int main(void) {
    stbIniCache_t table={0};
    cstring_t model = NULL;
    char synthetic[]="\xef\xbb\xbf[nmdm]\nfile=units\\creeps\\Medivh\\Medivh\n[hide]\nfile=_\n[empt]\nfile=\n";
    require(Stb_IniCacheLoadBuffer(&table, synthetic),"synthetic parse");
    require(G_ApplyUnitSkinModelPath(&table,id("nmdm"),&model), "synthetic fallback");
    require(!strcmp(model,"units\\creeps\\Medivh\\Medivh"),"synthetic output");
    require(!G_ApplyUnitSkinModelPath(&table,id("nmdm"),&model),"does not override existing");
    free((void*)model); model = NULL;
    require(!G_ApplyUnitSkinModelPath(&table,id("hide"),&model),"underscore ignored");
    require(!G_ApplyUnitSkinModelPath(&table,id("empt"),&model),"empty ignored");
    require(!G_ApplyUnitSkinModelPath(&table,id("none"),&model),"missing ignored");
    Stb_IniCacheFree(&table);
    puts("PASS synthetic INI unit model path fallback and preservation");
    return 0;
}
