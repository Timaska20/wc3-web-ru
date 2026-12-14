#ifndef WC3_TEST_CASCLIB_H
#define WC3_TEST_CASCLIB_H

#include <cstdint>

typedef void *HANDLE;
typedef uint32_t DWORD;
typedef DWORD *PDWORD;
typedef unsigned long long ULONGLONG;
typedef ULONGLONG *PULONGLONG;

#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
#define CASC_OPEN_BY_NAME 0
#define CASC_STRICT_DATA_CHECK 0x10

struct CASC_FIND_DATA {
    ULONGLONG FileSize;
    char szFileName[1024];
};

extern "C" {
bool CascOpenStorage(const char *, DWORD, HANDLE *);
bool CascCloseStorage(HANDLE);
bool CascOpenFile(HANDLE, const void *, DWORD, DWORD, HANDLE *);
bool CascGetFileSize64(HANDLE, PULONGLONG);
bool CascReadFile(HANDLE, void *, DWORD, PDWORD);
bool CascCloseFile(HANDLE);
HANDLE CascFindFirstFile(HANDLE, const char *, CASC_FIND_DATA *, const char *);
bool CascFindNextFile(HANDLE, CASC_FIND_DATA *);
bool CascFindClose(HANDLE);
DWORD GetCascError();
}
#endif
