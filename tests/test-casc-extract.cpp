// Test the extractor's file handling without an installation or CascLib.
#define main wc3_extractor_main
#include "../tools/casc-extract/wc3casc.cpp"
#undef main

#include <cassert>
#include <dirent.h>

static int scenario = 0;
static int cursor = 0;

extern "C" bool CascOpenFile(HANDLE, const void *, DWORD, DWORD flags, HANDLE *file) {
    assert(flags & CASC_STRICT_DATA_CHECK);
    *file = reinterpret_cast<HANDLE>(1);
    cursor = 0;
    return true;
}
extern "C" bool CascGetFileSize64(HANDLE, PULONGLONG size) {
    if (scenario == 4) return false;
    *size = scenario == 3 ? 0 : 3;
    return true;
}
extern "C" bool CascReadFile(HANDLE, void *buffer, DWORD, PDWORD size) {
    if (scenario == 1) return false;
    if (cursor++ || scenario == 3) { *size = 0; return true; }
    *size = scenario == 2 ? 2 : 3;
    memcpy(buffer, "abc", *size);
    return true;
}
extern "C" bool CascCloseFile(HANDLE) { return true; }
extern "C" DWORD GetCascError() { return 123; }

static void assertContents(const std::string &path, const char *expected) {
    FILE *file = fopen(path.c_str(), "rb");
    assert(file);
    char data[8] = {};
    assert(fread(data, 1, sizeof(data), file) == strlen(expected));
    assert(!fclose(file));
    assert(!strcmp(data, expected));
}

static void assertOnlyOutput(const char *dir) {
    DIR *directory = opendir(dir);
    assert(directory);
    while (dirent *entry = readdir(directory))
        assert(!strcmp(entry->d_name, ".") || !strcmp(entry->d_name, "..") ||
               !strcmp(entry->d_name, "output"));
    closedir(directory);
}

int main() {
    char directory[] = "/tmp/wc3-extract-test.XXXXXX";
    assert(mkdtemp(directory));
    std::string path = std::string(directory) + "/output";
    FILE *file = fopen(path.c_str(), "wb");
    assert(file && fputs("old", file) >= 0 && !fclose(file));
    unsigned long long bytes = 0;
    ExtractError error = {};

    scenario = 4;
    assert(!writeFile(reinterpret_cast<HANDLE>(1), "x", path, &bytes, &error));
    assert(!strcmp(error.stage, "size") && error.code == 123);
    assertContents(path, "old");
    assertOnlyOutput(directory);

    scenario = 1;
    assert(!writeFile(reinterpret_cast<HANDLE>(1), "x", path, &bytes, &error));
    assert(!strcmp(error.stage, "read") && error.code == 123);
    assertContents(path, "old");
    assertOnlyOutput(directory);

    scenario = 2;
    assert(!writeFile(reinterpret_cast<HANDLE>(1), "x", path, &bytes, &error));
    assert(!strcmp(error.stage, "size-mismatch"));
    assertContents(path, "old");
    assertOnlyOutput(directory);

    scenario = 0;
    assert(writeFile(reinterpret_cast<HANDLE>(1), "x", path, &bytes, &error));
    assertContents(path, "abc");
    assertOnlyOutput(directory);

    scenario = 3;
    assert(writeFile(reinterpret_cast<HANDLE>(1), "x", path, &bytes, &error));
    assertContents(path, "");
    assertOnlyOutput(directory);
    assert(!unlink(path.c_str()));
    assert(!rmdir(directory));
    puts("CASC extractor atomic write tests passed");
}
