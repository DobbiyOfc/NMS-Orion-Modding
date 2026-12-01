#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <tlhelp32.h>

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <cwctype>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <vector>

namespace orion::bootstrap {

struct PeIdentity {
    uint32_t time_date_stamp = 0;
    uint32_t size_of_image = 0;
    uint32_t export_rva = 0;
    bool valid = false;
};

struct RemoteModuleInfo {
    uintptr_t base = 0;
    uint32_t size = 0;
    std::wstring exe_path;
    bool found = false;
};

inline std::wstring NormalizeCanonicalPath(const std::wstring& path) {
    if (path.empty()) return L"";
    std::wstring resolved;
    HANDLE hFile = CreateFileW(
        path.c_str(),
        0,
        FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        nullptr,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        nullptr);
    if (hFile != INVALID_HANDLE_VALUE) {
        DWORD needed = GetFinalPathNameByHandleW(hFile, nullptr, 0, VOLUME_NAME_DOS);
        if (needed > 0) {
            std::wstring buf(static_cast<size_t>(needed), L'\0');
            DWORD written = GetFinalPathNameByHandleW(hFile, buf.data(), needed, VOLUME_NAME_DOS);
            if (written > 0 && written < needed) {
                buf.resize(written);
                resolved = std::move(buf);
            }
        }
        CloseHandle(hFile);
    }

    if (resolved.empty()) {
        std::error_code ec;
        auto canon = std::filesystem::weakly_canonical(std::filesystem::path(path), ec);
        if (ec) return L"";
        resolved = canon.wstring();
    }

    if (resolved.rfind(L"\\\\?\\UNC\\", 0) == 0) {
        resolved = L"\\\\" + resolved.substr(8);
    } else if (resolved.rfind(L"\\\\?\\", 0) == 0) {
        resolved = resolved.substr(4);
    }

    for (auto& ch : resolved) {
        if (ch == L'/') ch = L'\\';
        else ch = static_cast<wchar_t>(std::towlower(ch));
    }
    return resolved;
}

inline bool AreCanonicalPathsEqual(const std::wstring& a, const std::wstring& b) {
    std::wstring ca = NormalizeCanonicalPath(a);
    std::wstring cb = NormalizeCanonicalPath(b);
    return !ca.empty() && !cb.empty() && ca == cb;
}

inline bool ComputeFileSha256Hex(const std::wstring& path, std::string& out_hex) {
    out_hex.clear();
    std::ifstream f(std::filesystem::path(path), std::ios::binary);
    if (!f.is_open()) return false;

    BCRYPT_ALG_HANDLE hAlg = nullptr;
    BCRYPT_HASH_HANDLE hHash = nullptr;
    DWORD hashObjSize = 0, cbData = 0, hashLen = 0;
    if (!BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))) {
        return false;
    }
    if (!BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&hashObjSize), sizeof(DWORD), &cbData, 0)) ||
        !BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_HASH_LENGTH, reinterpret_cast<PUCHAR>(&hashLen), sizeof(DWORD), &cbData, 0)) ||
        hashObjSize == 0 || hashLen == 0) {
        BCryptCloseAlgorithmProvider(hAlg, 0);
        return false;
    }

    std::vector<UCHAR> hashObj(hashObjSize);
    std::vector<UCHAR> hash(hashLen);
    bool ok = false;
    if (BCRYPT_SUCCESS(BCryptCreateHash(hAlg, &hHash, hashObj.data(), hashObjSize, nullptr, 0, 0))) {
        std::vector<char> chunk(65536);
        ok = true;
        while (f.good()) {
            f.read(chunk.data(), static_cast<std::streamsize>(chunk.size()));
            std::streamsize got = f.gcount();
            if (got > 0) {
                if (!BCRYPT_SUCCESS(BCryptHashData(hHash, reinterpret_cast<PUCHAR>(chunk.data()), static_cast<ULONG>(got), 0))) {
                    ok = false;
                    break;
                }
            }
        }
        if (ok && f.bad()) {
            ok = false;
        }
        if (ok && BCRYPT_SUCCESS(BCryptFinishHash(hHash, hash.data(), hashLen, 0))) {
            std::ostringstream oss;
            oss << std::hex << std::setfill('0');
            for (UCHAR b : hash) oss << std::setw(2) << static_cast<int>(b);
            out_hex = oss.str();
        } else {
            ok = false;
        }
        BCryptDestroyHash(hHash);
    }
    BCryptCloseAlgorithmProvider(hAlg, 0);
    return ok && out_hex.size() == 64;
}

inline bool ReadLocalPeIdentity(const std::wstring& dll_path, const char* export_name, PeIdentity& out) {
    out = PeIdentity{};
    if (!export_name || !export_name[0]) return false;

    std::ifstream f(std::filesystem::path(dll_path), std::ios::binary | std::ios::ate);
    if (!f.is_open()) return false;
    const auto raw_sz = f.tellg();
    if (raw_sz < static_cast<std::streamoff>(sizeof(IMAGE_DOS_HEADER))) return false;
    const size_t file_sz = static_cast<size_t>(raw_sz);
    f.seekg(0, std::ios::beg);
    std::vector<uint8_t> bytes(file_sz);
    if (!f.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(file_sz))) return false;

    IMAGE_DOS_HEADER dos{};
    std::memcpy(&dos, bytes.data(), sizeof(dos));
    if (dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < static_cast<LONG>(sizeof(IMAGE_DOS_HEADER))) return false;
    const size_t nt_off = static_cast<size_t>(dos.e_lfanew);
    if (nt_off + sizeof(IMAGE_NT_HEADERS64) > file_sz) return false;

    IMAGE_NT_HEADERS64 nt{};
    std::memcpy(&nt, bytes.data() + nt_off, sizeof(nt));
    if (nt.Signature != IMAGE_NT_SIGNATURE || nt.OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC) return false;

    out.time_date_stamp = nt.FileHeader.TimeDateStamp;
    out.size_of_image = nt.OptionalHeader.SizeOfImage;

    const auto& exp_entry = nt.OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if (exp_entry.VirtualAddress == 0 || exp_entry.Size < sizeof(IMAGE_EXPORT_DIRECTORY)) return false;

    const size_t sec_off = nt_off + offsetof(IMAGE_NT_HEADERS64, OptionalHeader) + nt.FileHeader.SizeOfOptionalHeader;
    const size_t num_secs = nt.FileHeader.NumberOfSections;
    if (sec_off + num_secs * sizeof(IMAGE_SECTION_HEADER) > file_sz) return false;
    std::vector<IMAGE_SECTION_HEADER> secs(num_secs);
    if (num_secs > 0) {
        std::memcpy(secs.data(), bytes.data() + sec_off, num_secs * sizeof(IMAGE_SECTION_HEADER));
    }

    auto rva_to_off = [&](uint32_t rva, size_t& file_off) -> bool {
        if (rva < nt.OptionalHeader.SizeOfHeaders) {
            if (rva >= file_sz) return false;
            file_off = rva;
            return true;
        }
        for (const auto& sec : secs) {
            uint32_t span = (std::max)(sec.Misc.VirtualSize, sec.SizeOfRawData);
            if (rva >= sec.VirtualAddress && span > (rva - sec.VirtualAddress)) {
                size_t delta = static_cast<size_t>(rva - sec.VirtualAddress);
                if (delta >= sec.SizeOfRawData) return false;
                size_t off = static_cast<size_t>(sec.PointerToRawData) + delta;
                if (off >= file_sz) return false;
                file_off = off;
                return true;
            }
        }
        return false;
    };

    size_t exp_off = 0;
    if (!rva_to_off(exp_entry.VirtualAddress, exp_off) || exp_off + sizeof(IMAGE_EXPORT_DIRECTORY) > file_sz) return false;
    IMAGE_EXPORT_DIRECTORY exp_dir{};
    std::memcpy(&exp_dir, bytes.data() + exp_off, sizeof(exp_dir));

    if (exp_dir.NumberOfNames == 0 || exp_dir.NumberOfNames > 65536 ||
        exp_dir.NumberOfFunctions == 0 || exp_dir.NumberOfFunctions > 65536) {
        return false;
    }

    size_t names_off = 0, ords_off = 0, funcs_off = 0;
    if (!rva_to_off(exp_dir.AddressOfNames, names_off) ||
        !rva_to_off(exp_dir.AddressOfNameOrdinals, ords_off) ||
        !rva_to_off(exp_dir.AddressOfFunctions, funcs_off)) {
        return false;
    }
    if (names_off + static_cast<size_t>(exp_dir.NumberOfNames) * sizeof(uint32_t) > file_sz ||
        ords_off + static_cast<size_t>(exp_dir.NumberOfNames) * sizeof(uint16_t) > file_sz ||
        funcs_off + static_cast<size_t>(exp_dir.NumberOfFunctions) * sizeof(uint32_t) > file_sz) {
        return false;
    }

    for (uint32_t i = 0; i < exp_dir.NumberOfNames; ++i) {
        uint32_t name_rva = 0;
        std::memcpy(&name_rva, bytes.data() + names_off + static_cast<size_t>(i) * 4, 4);
        size_t name_off = 0;
        if (!rva_to_off(name_rva, name_off)) continue;
        size_t max_len = file_sz - name_off;
        const char* name_ptr = reinterpret_cast<const char*>(bytes.data() + name_off);
        size_t actual_len = strnlen(name_ptr, max_len);
        if (actual_len == max_len) continue;
        if (std::strcmp(name_ptr, export_name) == 0) {
            uint16_t ord = 0;
            std::memcpy(&ord, bytes.data() + ords_off + static_cast<size_t>(i) * 2, 2);
            if (ord >= exp_dir.NumberOfFunctions) return false;
            uint32_t func_rva = 0;
            std::memcpy(&func_rva, bytes.data() + funcs_off + static_cast<size_t>(ord) * 4, 4);
            if (func_rva == 0) return false;
            // Reject forwarded exports
            if (func_rva >= exp_entry.VirtualAddress &&
                func_rva < exp_entry.VirtualAddress + exp_entry.Size) {
                return false;
            }
            out.export_rva = func_rva;
            out.valid = true;
            return true;
        }
    }
    return false;
}

inline bool ReadRemotePeIdentity(HANDLE hProc, uintptr_t remote_base, const char* export_name, PeIdentity& out) {
    out = PeIdentity{};
    if (!hProc || !remote_base || !export_name || !export_name[0]) return false;

    auto read_mem = [&](uintptr_t addr, void* dst, size_t sz) -> bool {
        SIZE_T got = 0;
        return ReadProcessMemory(hProc, reinterpret_cast<LPCVOID>(addr), dst, sz, &got) != 0 && got == sz;
    };

    IMAGE_DOS_HEADER dos{};
    if (!read_mem(remote_base, &dos, sizeof(dos))) return false;
    if (dos.e_magic != IMAGE_DOS_SIGNATURE || dos.e_lfanew < static_cast<LONG>(sizeof(IMAGE_DOS_HEADER)) || dos.e_lfanew > 0x10000) {
        return false;
    }

    IMAGE_NT_HEADERS64 nt{};
    if (!read_mem(remote_base + static_cast<uintptr_t>(dos.e_lfanew), &nt, sizeof(nt))) return false;
    if (nt.Signature != IMAGE_NT_SIGNATURE || nt.OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC) {
        return false;
    }

    out.time_date_stamp = nt.FileHeader.TimeDateStamp;
    out.size_of_image = nt.OptionalHeader.SizeOfImage;
    if (out.size_of_image < sizeof(IMAGE_NT_HEADERS64)) return false;

    const auto& exp_entry = nt.OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT];
    if (exp_entry.VirtualAddress == 0 || exp_entry.Size < sizeof(IMAGE_EXPORT_DIRECTORY) ||
        exp_entry.VirtualAddress >= out.size_of_image ||
        exp_entry.Size > out.size_of_image - exp_entry.VirtualAddress) {
        return false;
    }

    IMAGE_EXPORT_DIRECTORY exp_dir{};
    if (!read_mem(remote_base + exp_entry.VirtualAddress, &exp_dir, sizeof(exp_dir))) return false;
    if (exp_dir.NumberOfNames == 0 || exp_dir.NumberOfNames > 65536 ||
        exp_dir.NumberOfFunctions == 0 || exp_dir.NumberOfFunctions > 65536) {
        return false;
    }

    const size_t names_bytes = static_cast<size_t>(exp_dir.NumberOfNames) * sizeof(uint32_t);
    const size_t ords_bytes = static_cast<size_t>(exp_dir.NumberOfNames) * sizeof(uint16_t);
    const size_t funcs_bytes = static_cast<size_t>(exp_dir.NumberOfFunctions) * sizeof(uint32_t);
    if (exp_dir.AddressOfNames >= out.size_of_image || names_bytes > out.size_of_image - exp_dir.AddressOfNames ||
        exp_dir.AddressOfNameOrdinals >= out.size_of_image || ords_bytes > out.size_of_image - exp_dir.AddressOfNameOrdinals ||
        exp_dir.AddressOfFunctions >= out.size_of_image || funcs_bytes > out.size_of_image - exp_dir.AddressOfFunctions) {
        return false;
    }

    std::vector<uint32_t> name_rvas(exp_dir.NumberOfNames);
    std::vector<uint16_t> ordinals(exp_dir.NumberOfNames);
    std::vector<uint32_t> func_rvas(exp_dir.NumberOfFunctions);
    if (!read_mem(remote_base + exp_dir.AddressOfNames, name_rvas.data(), names_bytes) ||
        !read_mem(remote_base + exp_dir.AddressOfNameOrdinals, ordinals.data(), ords_bytes) ||
        !read_mem(remote_base + exp_dir.AddressOfFunctions, func_rvas.data(), funcs_bytes)) {
        return false;
    }

    for (uint32_t i = 0; i < exp_dir.NumberOfNames; ++i) {
        uint32_t nrva = name_rvas[i];
        if (nrva == 0 || nrva >= out.size_of_image) continue;
        size_t max_read = (std::min)(static_cast<size_t>(256), static_cast<size_t>(out.size_of_image - nrva));
        char buf[256]{};
        if (!read_mem(remote_base + nrva, buf, max_read)) continue;
        size_t len = strnlen(buf, max_read);
        if (len == max_read) continue;
        if (std::strcmp(buf, export_name) == 0) {
            uint16_t ord = ordinals[i];
            if (ord >= exp_dir.NumberOfFunctions) return false;
            uint32_t func_rva = func_rvas[ord];
            if (func_rva == 0 || func_rva >= out.size_of_image) return false;
            if (func_rva >= exp_entry.VirtualAddress &&
                func_rva < exp_entry.VirtualAddress + exp_entry.Size) {
                return false;
            }
            out.export_rva = func_rva;
            out.valid = true;
            return true;
        }
    }
    return false;
}

inline RemoteModuleInfo FindRemoteModuleInfo(DWORD pid, const wchar_t* mod_name) {
    RemoteModuleInfo info;
    if (!mod_name || !mod_name[0]) return info;
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid);
    if (snap == INVALID_HANDLE_VALUE) return info;
    MODULEENTRY32W me{};
    me.dwSize = sizeof(me);
    if (Module32FirstW(snap, &me)) {
        do {
            if (_wcsicmp(me.szModule, mod_name) == 0) {
                info.base = reinterpret_cast<uintptr_t>(me.modBaseAddr);
                info.size = static_cast<uint32_t>(me.modBaseSize);
                info.exe_path = me.szExePath;
                info.found = (info.base != 0);
                break;
            }
        } while (Module32NextW(snap, &me));
    }
    CloseHandle(snap);
    return info;
}

inline bool ValidateRemoteDllIdentity(
    HANDLE hProc,
    const RemoteModuleInfo& remote_mod,
    const std::wstring& local_dll_path,
    const char* required_export,
    PeIdentity& out_remote_pe,
    std::string& out_error)
{
    out_remote_pe = PeIdentity{};
    out_error.clear();

    if (!remote_mod.found || remote_mod.base == 0 || remote_mod.exe_path.empty()) {
        out_error = "Remote module not found or missing module path";
        return false;
    }

    PeIdentity local_pe{};
    if (!ReadLocalPeIdentity(local_dll_path, required_export, local_pe) || !local_pe.valid || local_pe.export_rva == 0) {
        out_error = std::string("Local DLL missing valid PE64 header or export: ") + (required_export ? required_export : "");
        return false;
    }

    if (!AreCanonicalPathsEqual(local_dll_path, remote_mod.exe_path)) {
        out_error = "Canonical DLL path mismatch between requested DLL and loaded remote module";
        return false;
    }

    std::string local_sha;
    std::string remote_disk_sha;
    if (!ComputeFileSha256Hex(local_dll_path, local_sha) ||
        !ComputeFileSha256Hex(remote_mod.exe_path, remote_disk_sha) ||
        local_sha != remote_disk_sha) {
        out_error = "SHA-256 mismatch between local DLL and loaded remote module";
        return false;
    }

    if (!ReadRemotePeIdentity(hProc, remote_mod.base, required_export, out_remote_pe) || !out_remote_pe.valid) {
        out_error = "Failed reading remote PE header or required export from target process";
        return false;
    }

    if (out_remote_pe.time_date_stamp != local_pe.time_date_stamp ||
        out_remote_pe.size_of_image != local_pe.size_of_image ||
        (remote_mod.size != 0 && remote_mod.size != local_pe.size_of_image)) {
        out_error = "Remote PE TimeDateStamp or SizeOfImage does not match local DLL";
        return false;
    }

    if (out_remote_pe.export_rva != local_pe.export_rva) {
        out_error = "Remote export RVA does not match local PE export RVA";
        return false;
    }

    return true;
}

} // namespace orion::bootstrap
