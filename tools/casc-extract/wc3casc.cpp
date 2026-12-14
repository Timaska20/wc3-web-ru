// wc3casc — minimal CascLib CLI for extracting Warcraft III (Reforged)
// CASC storages into a loose tree. Point <storage> at your own Warcraft III
// installation directory (the one containing .build.info / Data).
// modes:
//   list        <storage> <outListFile>
//   extract     <storage> <name> <outFile>
//   extract-mask<storage> <mask> <outDir>       (names 'war3.mpq:a/b' -> outDir/war3.mpq/a/b)
// Builds against CascLib (github.com/ladislav-zezula/CascLib); see build.sh.
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <cerrno>
#include <string>
#include <vector>
#include <sys/stat.h>
#include <unistd.h>
#include "CascLib.h"

static void mkdirs(const std::string &path) {
    std::string cur;
    for (char c : path) {
        cur += c;
        if (c == '/') mkdir(cur.c_str(), 0755);
    }
    mkdir(path.c_str(), 0755);
}

static std::string nameToPath(const std::string &name) {
    std::string out;
    out.reserve(name.size());
    for (char c : name) out += (c == ':' || c == '\\') ? '/' : c;
    return out;
}

struct ExtractError {
    const char *stage;
    const char *domain;
    unsigned long code;
};

static bool writeFile(HANDLE storage, const char *name, const std::string &dest,
                      unsigned long long *bytesOut, ExtractError *error) {
    auto fail = [error](const char *stage, const char *domain, unsigned long code) {
        if (error) *error = {stage, domain, code};
        return false;
    };
    HANDLE f = NULL;
    if (!CascOpenFile(storage, name, 0, CASC_OPEN_BY_NAME | CASC_STRICT_DATA_CHECK, &f))
        return fail("open", "casc", GetCascError());

    ULONGLONG expected = 0;
    if (!CascGetFileSize64(f, &expected)) {
        unsigned long code = GetCascError();
        CascCloseFile(f);
        return fail("size", "casc", code);
    }
    size_t slash = dest.find_last_of('/');
    if (slash != std::string::npos) mkdirs(dest.substr(0, slash));
    std::string pattern = dest + ".tmp.XXXXXX";
    std::vector<char> temp(pattern.begin(), pattern.end());
    temp.push_back('\0');
    int fd = mkstemp(temp.data());
    if (fd < 0) {
        int code = errno;
        CascCloseFile(f);
        return fail("temporary-file", "errno", code);
    }
    FILE *out = fdopen(fd, "wb");
    if (!out) {
        int code = errno;
        close(fd);
        unlink(temp.data());
        CascCloseFile(f);
        return fail("fdopen", "errno", code);
    }
    char buf[0x10000];
    DWORD got = 0;
    unsigned long long total = 0;
    bool ok = true;
    for (;;) {
        if (!CascReadFile(f, buf, sizeof(buf), &got)) {
            fail("read", "casc", GetCascError());
            ok = false;
            break;
        }
        if (got == 0) break;
        if (fwrite(buf, 1, got, out) != got) {
            fail("write", "errno", errno);
            ok = false;
            break;
        }
        total += got;
    }
    if (ok && total != expected) {
        fail("size-mismatch", "bytes-read", static_cast<unsigned long>(total));
        ok = false;
    }
    if (fclose(out) != 0 && ok) {
        fail("close", "errno", errno);
        ok = false;
    }
    CascCloseFile(f);
    if (bytesOut) *bytesOut = total;
    if (ok && rename(temp.data(), dest.c_str()) != 0) {
        fail("rename", "errno", errno);
        ok = false;
    }
    if (!ok) unlink(temp.data());
    return ok;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage:\n  %s list <storage> [outListFile]\n  %s extract <storage> <name> <outFile>\n  %s extract-mask <storage> <mask> <outDir>\n",
                argv[0], argv[0], argv[0]);
        return 2;
    }
    const char *mode = argv[1];
    HANDLE storage = NULL;
    if (!CascOpenStorage(argv[2], 0, &storage)) {
        fprintf(stderr, "CascOpenStorage(%s) failed: err=%u\n", argv[2], GetCascError());
        return 1;
    }
    printf("storage opened: %s\n", argv[2]);

    if (!strcmp(mode, "list")) {
        const char *outList = (argc > 3) ? argv[3] : "casc-list.txt";
        FILE *lf = fopen(outList, "w");
        CASC_FIND_DATA fd;
        memset(&fd, 0, sizeof(fd));
        HANDLE h = CascFindFirstFile(storage, "*", &fd, NULL);
        long long n = 0;
        if (h && h != INVALID_HANDLE_VALUE) {
            do {
                n++;
                if (lf) fprintf(lf, "%llu\t%s\n", (unsigned long long)fd.FileSize, fd.szFileName);
                if (n <= 30) printf("  %s\n", fd.szFileName);
            } while (CascFindNextFile(h, &fd));
            CascFindClose(h);
        } else {
            fprintf(stderr, "find failed err=%u\n", GetCascError());
        }
        if (lf) fclose(lf);
        printf("total files: %lld (list written to %s)\n", n, outList);
    } else if (!strcmp(mode, "extract")) {
        if (argc < 5) { fprintf(stderr, "extract needs <storage> <name> <outFile>\n"); return 2; }
        unsigned long long total = 0;
        ExtractError error = {};
        if (!writeFile(storage, argv[3], argv[4], &total, &error)) {
            fprintf(stderr, "extract failed for %s (%s %s=%lu)\n", argv[3], error.stage, error.domain, error.code);
            return 1;
        }
        printf("extracted %s -> %s (%llu bytes)\n", argv[3], argv[4], total);
    } else if (!strcmp(mode, "extract-mask")) {
        if (argc < 5) { fprintf(stderr, "extract-mask needs <storage> <mask> <outDir>\n"); return 2; }
        std::string outDir = argv[4];
        CASC_FIND_DATA fd;
        memset(&fd, 0, sizeof(fd));
        HANDLE h = CascFindFirstFile(storage, argv[3], &fd, NULL);
        long long ok = 0, fail = 0;
        if (h && h != INVALID_HANDLE_VALUE) {
            do {
                std::string dest = outDir + "/" + nameToPath(fd.szFileName);
                unsigned long long total = 0;
                ExtractError error = {};
                if (writeFile(storage, fd.szFileName, dest, &total, &error)) {
                    ok++;
                    if (ok % 500 == 0) printf("  ... %lld files\n", ok);
                } else {
                    fail++;
                    fprintf(stderr, "  FAIL(%s %s=%lu): %s\n", error.stage, error.domain, error.code, fd.szFileName);
                }
            } while (CascFindNextFile(h, &fd));
            CascFindClose(h);
        } else {
            fprintf(stderr, "find failed err=%u\n", GetCascError());
        }
        printf("extract-mask done: ok=%lld fail=%lld -> %s\n", ok, fail, argv[4]);
    } else if (!strcmp(mode, "extract-list")) {
        if (argc < 5) { fprintf(stderr, "extract-list needs <storage> <nameFile> <outDir>\n"); return 2; }
        std::string outDir = argv[4];
        FILE *nl = fopen(argv[3], "r");
        if (!nl) { fprintf(stderr, "cannot open %s\n", argv[3]); return 2; }
        char line[4096];
        long long ok = 0, fail = 0;
        while (fgets(line, sizeof(line), nl)) {
            size_t len = strlen(line);
            while (len && (line[len - 1] == '\n' || line[len - 1] == '\r')) line[--len] = 0;
            if (!len) continue;
            std::string dest = outDir + "/" + nameToPath(line);
            unsigned long long total = 0;
            ExtractError error = {};
            if (writeFile(storage, line, dest, &total, &error)) {
                ok++;
                if (ok % 1000 == 0) printf("  ... %lld files\n", ok);
            } else {
                fail++;
                fprintf(stderr, "  FAIL(%s %s=%lu): %s\n", error.stage, error.domain, error.code, line);
            }
        }
        fclose(nl);
        printf("extract-list done: ok=%lld fail=%lld -> %s\n", ok, fail, argv[4]);
    } else {
        fprintf(stderr, "unknown mode %s\n", mode);
        return 2;
    }

    CascCloseStorage(storage);
    return 0;
}
