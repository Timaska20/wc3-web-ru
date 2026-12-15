#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "games/warcraft-3/game/g_metadata.c"
static const char *data_root;
string_t FS_ReadFileIntoString(cstring_t name) {
    char path[1024], rel[512];
    snprintf(rel,sizeof(rel),"%s",name);
    for(char *p=rel;*p;p++){ if(*p=='\\') *p='/'; else if(*p>='A'&&*p<='Z') *p += 'a'-'A'; }
    snprintf(path,sizeof(path),"%s/%s",data_root,rel);
    FILE *f=fopen(path,"rb"); if(!f)return NULL;
    fseek(f,0,SEEK_END);long n=ftell(f);rewind(f);char *b=malloc(n+1);assert(b);assert(fread(b,1,n,f)==(size_t)n);b[n]=0;fclose(f);return b;
}
void FS_FreeFileString(string_t b){free(b);}
int main(int argc,char **argv){
    assert(argc==2);data_root=argv[1];
    Doodads_t doods[3]={{0}}; DestructableData_t dests[3]={{0}};
    memcpy(&doods[0].id,"LRrk",4);memcpy(&doods[1].id,"LRrk",4);memcpy(&doods[2].id,"XXXX",4);
    memcpy(&dests[0].id,"LTlt",4);memcpy(&dests[1].id,"LTlt",4);memcpy(&dests[2].id,"XXXX",4);
    doods[1].file=strdup("existing.doodad");doods[1].numVar=8;
    dests[1].file=strdup("existing.tree");dests[1].numVar=7;
    g_Doodads=doods;g_DoodadsCount=3;g_DestructableData=dests;g_DestructableDataCount=3;
    G_ApplyModernScenerySkins();
    assert(doods[0].file && strstr(doods[0].file,"Lords_Rock"));assert(doods[0].numVar==10);
    assert(dests[0].file && strstr(dests[0].file,"LordaeronTree"));assert(dests[0].numVar==10);
    assert(dests[0].textureFile && strstr(dests[0].textureFile,"LordaeronSummerTree"));
    assert(strcmp(doods[1].file,"existing.doodad")==0 && doods[1].numVar==8);
    assert(strcmp(dests[1].file,"existing.tree")==0 && dests[1].numVar==7);
    assert(!doods[2].file && !dests[2].file);
    free((void*)doods[0].file);free((void*)doods[1].file);free((void*)dests[0].file);free((void*)dests[0].textureFile);free((void*)dests[0].texID);free((void*)dests[0].shadow);free((void*)dests[1].file);
    puts("PASS real skin parsing, absent row and existing art preservation");
}
