#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "client/cl_configstrings.c"
struct client_state cl;
refExport_t re;
static unsigned reads, loads, releases, frees;
static int file_present; /* 0 absent, 1 either format, 2 MDL only */
static char last_path[512];
static unsigned char file_data;
static void *fake_portrait = (void *)0x1234;
static void *fake_unit = (void *)0x5678;
handle_t FS_ReadFile(cstring_t filename, uint32_t *size) {
    reads++;
    snprintf(last_path, sizeof(last_path), "%s", filename);
    if (!file_present || (file_present == 2 && !strstr(filename, ".mdl"))) return NULL;
    *size = 1;
    return &file_data;
}
void FS_FreeFile(void *data) { assert(data == &file_data); frees++; }
static model_t *Load(cstring_t filename) {
    loads++;
    return strstr(filename, "_Portrait") ? fake_portrait : fake_unit;
}
static void Release(model_t *model) { assert(model); releases++; }
int main(void) {
    char out[512], short_buf[8];
    assert(CL_PortraitPath("units\\orc\\Thrall\\Thrall", out, sizeof(out)) && !strcmp(out, "units\\orc\\Thrall\\Thrall_Portrait.mdx"));
    assert(CL_PortraitPath("units/Thrall.MDL", out, sizeof(out)) && !strcmp(out, "units/Thrall_Portrait.mdx"));
    assert(CL_PortraitPath("units/Thrall.MDX", out, sizeof(out)) && !strcmp(out, "units/Thrall_Portrait.mdx"));
    assert(CL_PortraitPath("units/model.m3", out, sizeof(out)) && !strcmp(out, "units/model_Portrait.m3"));
    assert(!CL_PortraitPath("units/model.invalid", out, sizeof(out)));
    assert(!CL_PortraitPath("units/Thrall", short_buf, sizeof(short_buf)));
    re.LoadModel = Load; re.ReleaseModel = Release;
    strcpy(cl.configstrings[CS_MODELS + 3], "units\\orc\\Thrall\\Thrall");
    CL_RegisterModelConfigString(CS_MODELS + 3, false, NULL);
    assert(loads == 1 && reads == 0 && cl.models[3] == fake_unit);
    file_present = true;
    assert(CL_PortraitModel(3) == fake_portrait && reads == 1 && loads == 2 && frees == 1);
    assert(!strcmp(last_path, "units\\orc\\Thrall\\Thrall_Portrait.mdx"));
    assert(CL_PortraitModel(3) == fake_portrait && reads == 1 && loads == 2);
    CL_RegisterModelConfigString(CS_MODELS + 3, true, "different name");
    assert(releases == 2 && loads == 3);
    file_present = false;
    assert(CL_PortraitModel(3) == NULL && reads == 3 && loads == 3);
    assert(CL_PortraitModel(3) == NULL && reads == 3 && loads == 3);
    CL_RegisterModelConfigString(CS_MODELS + 3, true, "different name");
    file_present = 2;
    assert(CL_PortraitModel(3) == fake_portrait && reads == 5 && loads == 5 && frees == 2);
    assert(!strcmp(last_path, "units\\orc\\Thrall\\Thrall_Portrait.mdl"));
    assert(CL_PortraitModel(MAX_MODELS) == NULL);
    puts("PASS portrait path, lazy read/fetch, reuse, replacement, missing fallback");
}
