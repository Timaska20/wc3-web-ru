/* Standalone probe of the engine's actual static placement readers.
 * No game files are used: regression.py creates all supplied inputs. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#ifndef WC3_WORLD_SOURCE
#error WC3_WORLD_SOURCE must name the engine common/world.c
#endif
#include WC3_WORLD_SOURCE

static const char *fixture_path;
static uint32_t final_pos, final_size;
handle_t MemAlloc(long n) { return calloc(1, (size_t)n); }
void MemFree(handle_t p) { free(p); }
bool SFileOpenFileEx(handle_t a, const char *name, uint32_t scope, handle_t *result) {
    (void)a; (void)name; (void)scope; *result = fopen(fixture_path, "rb"); return *result != NULL;
}
bool SFileCloseFile(handle_t h) {
    FILE *f = (FILE *)h; final_pos = (uint32_t)ftell(f); fseek(f, 0, SEEK_END);
    final_size = (uint32_t)ftell(f); return fclose(f) == 0;
}
bool SFileReadFile(handle_t h, void *out, uint32_t n, uint32_t *actual, void *reserved) {
    (void)reserved; size_t got = fread(out, 1, n, (FILE *)h);
    if (actual) *actual = (uint32_t)got;
    return got == n;
}
uint32_t SFileGetFileSize(handle_t h, uint32_t *upper) {
    FILE *f = (FILE *)h; long pos = ftell(f); fseek(f, 0, SEEK_END); long n = ftell(f);
    fseek(f, pos, SEEK_SET); if (upper) *upper = 0; return (uint32_t)n;
}
uint32_t SFileSetFilePointer(handle_t h, int32_t dist, int32_t *high, uint32_t move) {
    (void)high; FILE *f = (FILE *)h; int origin = move == FILE_CURRENT ? SEEK_CUR : SEEK_SET;
    if (fseek(f, dist, origin)) return (uint32_t)-1;
    return (uint32_t)ftell(f);
}
int main(int argc, char **argv) {
    if (argc != 7) return 2;
    fixture_path = argv[2];
    world.info.fileFormat = (uint32_t)atoi(argv[3]);
    world.info.gameVersionMajor = (uint32_t)atoi(argv[4]);
    world.info.gameVersionMinor = (uint32_t)atoi(argv[5]);
    unsigned expected = (unsigned)strtoul(argv[6], NULL, 10);
    cm_placement_failed = false;
    if (strcmp(argv[1], "doo") == 0) {
        war3map_t map = {0}; unsigned char vertex = 0;
        map.width = 1; map.height = 1; map.vertices = &vertex; world.map = &map;
        CM_ReadDoodads((handle_t)1);
    } else if (strcmp(argv[1], "units") == 0) {
        CM_ReadUnitDoodads((handle_t)1);
    } else return 2;
    unsigned count = 0; doodad_t *d = world.doodads;
    while (d) { doodad_t *next = d->next; CM_FreeDoodadPlacementData(d); MemFree(d); d = next; count++; }
    if (cm_placement_failed || count != expected || final_pos != final_size) {
        fprintf(stderr, "failure=%d count=%u expected=%u pos=%u size=%u\n", cm_placement_failed, count, expected, final_pos, final_size);
        return 1;
    }
    return 0;
}
