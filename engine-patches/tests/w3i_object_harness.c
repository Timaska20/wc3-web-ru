#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "common/world.c"

bool SFileOpenFileEx(handle_t archive, cstring_t fileName, uint32_t searchScope, handle_t *file) { (void)fileName; (void)searchScope; *file=archive; rewind((FILE*)archive); return true; }
bool SFileCloseFile(handle_t file) { (void)file; return true; }
bool SFileReadFile(handle_t file, void *buffer, uint32_t toRead, uint32_t *bytesRead, void *overlapped) { (void)overlapped; size_t n=fread(buffer,1,toRead,(FILE*)file); if (bytesRead) *bytesRead=(uint32_t)n; return n==toRead; }
uint32_t SFileGetFileSize(handle_t file, uint32_t *highSize) { FILE *f=file; long p=ftell(f); fseek(f,0,SEEK_END);long n=ftell(f);fseek(f,p,SEEK_SET); if (highSize) *highSize=0;return (uint32_t)n; }
uint32_t SFileSetFilePointer(handle_t file, int32_t distance, int32_t *distanceHigh, uint32_t moveMethod) { (void)distanceHigh;FILE*f=file; int whence=moveMethod==FILE_BEGIN?SEEK_SET:moveMethod==FILE_CURRENT?SEEK_CUR:SEEK_END; if (fseek(f,distance,whence))return 0xffffffff; return (uint32_t)ftell(f); }
handle_t MemAlloc(long size){return calloc(1,(size_t)size);}
void MemFree(handle_t mem){free(mem);}
int main(int argc,char **argv) {
    if (argc != 3) return 2;
    FILE *f = fopen(argv[2], "rb");
    if (!f) return 3;
    if (!strcmp(argv[1], "setup") || !strcmp(argv[1], "full")) {
        mapInfo_t info = {0};
        bool ok = CM_ReadInfoInto(f, &info, !strcmp(argv[1], "setup"));
        fclose(f);
        if (!ok) { fprintf(stderr, "PARSE_FAILED\n"); return 1; }
        unsigned used=0;
        FOR_LOOP(i, MAX_PLAYERS) used += info.players[i].used;
        printf("v=%u major=%u used=%u teams=%u\n", info.fileFormat, info.gameVersionMajor, used, info.num_teams);
        return 0;
    }
    if (!strcmp(argv[1], "obj") || !strcmp(argv[1], "extended")) {
        unsigned n=0,m=0,mods=0; unitData_t *a=NULL,*b=NULL;
        CM_ReadObjectData(f, "synthetic", !strcmp(argv[1], "extended"), &n, &a, &m, &b);
        fclose(f);
        FOR_LOOP(i,n) mods+=a[i].numbeOfModifications;
        FOR_LOOP(i,m) mods+=b[i].numbeOfModifications;
        printf("orig=%u custom=%u mods=%u\n",n,m,mods);
        CM_FreeObjectOverrides(a,n); CM_FreeObjectOverrides(b,m);
        return 0;
    }
    fclose(f); return 2;
}
