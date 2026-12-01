// OrionModInstaller.exe — Zero-Dependency 1-Click Player Bootstrapper (C++17 Win32)
// Installs bundled OrionCore (winmm.dll + OrionCore.dll) into <NMS>\Binaries\ if missing/older
// and installs all *.orionmod packages into <NMS>\GAMEDATA\MODS\.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

static fs::path ReadRegPath(HKEY hive, const char* subkey, const char* value_name) {
    char buf[MAX_PATH * 2]{};
    DWORD sz = sizeof(buf);
    if (RegGetValueA(hive, subkey, value_name, RRF_RT_REG_SZ, nullptr, buf, &sz) == ERROR_SUCCESS && buf[0] != '\0') {
        return fs::path(buf);
    }
    return {};
}

static std::vector<fs::path> ParseSteamLibraryFolders(const fs::path& steam_root) {
    std::vector<fs::path> libs;
    if (steam_root.empty()) return libs;
    std::error_code ec;
    fs::path vdf = steam_root / "steamapps" / "libraryfolders.vdf";
    if (!fs::exists(vdf, ec)) return libs;
    std::ifstream in(vdf);
    std::string line;
    while (std::getline(in, line)) {
        auto key_pos = line.find("\"path\"");
        if (key_pos == std::string::npos) continue;
        auto q1 = line.find('"', key_pos + 6);
        if (q1 == std::string::npos) continue;
        auto q2 = line.find('"', q1 + 1);
        if (q2 == std::string::npos || q2 <= q1 + 1) continue;
        std::string raw = line.substr(q1 + 1, q2 - q1 - 1);
        std::string clean;
        clean.reserve(raw.size());
        for (size_t i = 0; i < raw.size(); ++i) {
            if (raw[i] == '\\' && i + 1 < raw.size() && raw[i + 1] == '\\') {
                clean.push_back('\\');
                ++i;
            } else {
                clean.push_back(raw[i]);
            }
        }
        libs.push_back(fs::path(clean) / "steamapps" / "common" / "No Man's Sky");
    }
    return libs;
}

static fs::path DetectNMSDir() {
    // 1. Check Windows Registry (Steam App 275850, SteamPath, GOG Galaxy)
    std::vector<fs::path> reg_candidates;
    if (auto p = ReadRegPath(HKEY_LOCAL_MACHINE, "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Steam App 275850", "InstallLocation"); !p.empty())
        reg_candidates.push_back(p);
    if (auto sp = ReadRegPath(HKEY_CURRENT_USER, "SOFTWARE\\Valve\\Steam", "SteamPath"); !sp.empty()) {
        reg_candidates.push_back(sp / "steamapps" / "common" / "No Man's Sky");
        for (auto& lib : ParseSteamLibraryFolders(sp)) reg_candidates.push_back(std::move(lib));
    }
    if (auto ip = ReadRegPath(HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\Valve\\Steam", "InstallPath"); !ip.empty()) {
        reg_candidates.push_back(ip / "steamapps" / "common" / "No Man's Sky");
        for (auto& lib : ParseSteamLibraryFolders(ip)) reg_candidates.push_back(std::move(lib));
    }
    if (auto gp = ReadRegPath(HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\GOG.com\\Games\\1446213994", "path"); !gp.empty())
        reg_candidates.push_back(gp);

    std::error_code ec;
    for (const auto& cand : reg_candidates) {
        if (!cand.empty() && fs::exists(cand / "Binaries" / "NMS.exe", ec)) {
            return cand;
        }
    }

    // 2. Scan common Steam / Game Pass / GOG locations across drives C..Z
    const char* rel_paths[] = {
        "Program Files (x86)\\Steam\\steamapps\\common\\No Man's Sky",
        "Program Files\\Steam\\steamapps\\common\\No Man's Sky",
        "SteamLibrary\\steamapps\\common\\No Man's Sky",
        "Steam\\steamapps\\common\\No Man's Sky",
        "Games\\SteamLibrary\\steamapps\\common\\No Man's Sky",
        "XboxGames\\No Man's Sky\\Content",
        "GOG Games\\No Man's Sky",
    };
    for (char drive = 'C'; drive <= 'Z'; ++drive) {
        std::string root = std::string(1, drive) + ":\\";
        if (GetDriveTypeA(root.c_str()) != DRIVE_FIXED) continue;
        for (const char* rel : rel_paths) {
            fs::path cand = fs::path(root) / rel;
            if (fs::exists(cand / "Binaries" / "NMS.exe", ec)) {
                return cand;
            }
        }
    }
    return {};
}

static bool CopyIfNewerOrMissing(const fs::path& src, const fs::path& dst) {
    std::error_code ec;
    if (!fs::exists(src, ec)) return false;
    if (fs::exists(dst, ec)) {
        auto t_src = fs::last_write_time(src, ec);
        auto t_dst = fs::last_write_time(dst, ec);
        if (t_dst >= t_src && fs::file_size(dst, ec) == fs::file_size(src, ec)) {
            return true; // Already up to date
        }
    }
    return fs::copy_file(src, dst, fs::copy_options::overwrite_existing, ec);
}

int WINAPI WinMain(HINSTANCE, HINSTANCE, LPSTR lpCmdLine, int) {
    char exe_buf[MAX_PATH]{};
    GetModuleFileNameA(nullptr, exe_buf, MAX_PATH);
    fs::path self_dir = fs::path(exe_buf).parent_path();

    fs::path nms_dir = DetectNMSDir();
    if (nms_dir.empty()) {
        MessageBoxA(nullptr,
                    "Could not auto-detect No Man's Sky.\n"
                    "Please extract the Binaries/ and GAMEDATA/ folders directly into your No Man's Sky game folder.",
                    "OrionCore Mod Installer", MB_OK | MB_ICONWARNING);
        return 1;
    }

    fs::path bin_dir = nms_dir / "Binaries";
    fs::path mods_dst = nms_dir / "GAMEDATA" / "MODS";
    std::error_code ec;

    if (lpCmdLine && std::string(lpCmdLine).find("--uninstall") != std::string::npos) {
        fs::remove(bin_dir / "winmm.dll", ec);
        fs::remove(bin_dir / "OrionCore.dll", ec);
        fs::remove(bin_dir / "orion_install.cfg", ec);
        fs::path bak_winmm = bin_dir / "winmm.dll.pre_orion_bak";
        if (fs::exists(bak_winmm, ec)) {
            fs::rename(bak_winmm, bin_dir / "winmm.dll", ec);
        }
        MessageBoxA(nullptr,
                    "OrionCore uninstalled and any previous winmm.dll backup was restored.",
                    "OrionCore Mod Installer", MB_OK | MB_ICONINFORMATION);
        return 0;
    }

    fs::create_directories(mods_dst, ec);

    // 1. Install or update OrionCore portable runtime (winmm.dll + OrionCore.dll) if bundled
    bool installed_core = false;
    fs::path bundled_winmm = self_dir / "Binaries" / "winmm.dll";
    fs::path bundled_core  = self_dir / "Binaries" / "OrionCore.dll";
    if (fs::exists(bundled_winmm, ec) && fs::exists(bundled_core, ec)) {
        // Remove dev orion_install.cfg if switching to portable mode
        fs::remove(bin_dir / "orion_install.cfg", ec);
        // Preserve any pre-existing winmm.dll (e.g. another proxy/loader) before overwriting
        fs::path dst_winmm = bin_dir / "winmm.dll";
        fs::path bak_winmm = bin_dir / "winmm.dll.pre_orion_bak";
        if (fs::exists(dst_winmm, ec) && !fs::exists(bak_winmm, ec)) {
            fs::copy_file(dst_winmm, bak_winmm, fs::copy_options::none, ec);
        }
        bool ok1 = CopyIfNewerOrMissing(bundled_winmm, dst_winmm);
        bool ok2 = CopyIfNewerOrMissing(bundled_core, bin_dir / "OrionCore.dll");
        installed_core = (ok1 && ok2);
        if (!installed_core) {
            MessageBoxA(nullptr,
                        "Failed to copy OrionCore DLLs. Make sure No Man's Sky is closed and try again.",
                        "OrionCore Mod Installer", MB_OK | MB_ICONERROR);
            return 2;
        }
    }

    // 2. Install all *.orionmod packages from self_dir/OrionMods/ or self_dir/
    int mod_count = 0;
    std::string installed_names;
    auto scan_and_copy = [&](const fs::path& folder) {
        if (!fs::exists(folder, ec)) return;
        for (const auto& ent : fs::directory_iterator(folder, ec)) {
            if (!ent.is_regular_file(ec)) continue;
            if (ent.path().extension() != ".orionmod") continue;
            fs::copy_file(ent.path(), mods_dst / ent.path().filename(), fs::copy_options::overwrite_existing, ec);
            if (!ec) {
                ++mod_count;
                installed_names += "  - " + ent.path().filename().string() + "\n";
            }
        }
    };
    scan_and_copy(self_dir / "GAMEDATA" / "MODS");
    scan_and_copy(self_dir / "OrionMods");
    scan_and_copy(self_dir);

    std::string msg = "Installation complete!\n\n";
    msg += "Game folder: " + nms_dir.string() + "\n";
    if (installed_core) {
        msg += "OrionCore Runtime: Installed / Up-to-date (Portable Luau Mode)\n";
    }
    if (mod_count > 0) {
        msg += "\nInstalled mods (" + std::to_string(mod_count) + "):\n" + installed_names;
    }
    msg += "\nYou can now launch No Man's Sky normally via Steam!";

    MessageBoxA(nullptr, msg.c_str(), "OrionCore Mod Installer", MB_OK | MB_ICONINFORMATION);
    return 0;
}
