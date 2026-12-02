// orion_wav2wem — Open-Source (MIT) WAV to Wwise .WEM Encoder for No Man's Sky
// Author: Orion Modding Project
// Supports standard RIFF/PCM WAV input (16-bit / 24-bit / 32-bit float) and outputs
// Wwise-compatible RIFF .WEM (PCM 0x0001 or Wwise IMA ADPCM 0x0002).

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr int kImaIndexTable[16] = {
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8
};

constexpr int kImaStepTable[89] = {
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
};

uint16_t ReadU16(const uint8_t* p) {
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

uint32_t ReadU32(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

void WriteU16(std::vector<uint8_t>& out, uint16_t v) {
    out.push_back(static_cast<uint8_t>(v & 0xFF));
    out.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
}

void WriteU32(std::vector<uint8_t>& out, uint32_t v) {
    out.push_back(static_cast<uint8_t>(v & 0xFF));
    out.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
    out.push_back(static_cast<uint8_t>((v >> 16) & 0xFF));
    out.push_back(static_cast<uint8_t>((v >> 24) & 0xFF));
}

struct WavPcm {
    uint16_t channels = 0;
    uint32_t sample_rate = 0;
    std::vector<int16_t> samples; // interleaved
};

bool LoadWav(const fs::path& path, WavPcm& wav, std::string& err) {
    std::ifstream f(path, std::ios::binary);
    if (!f.is_open()) {
        err = "Failed to open input WAV: " + path.string();
        return false;
    }
    std::vector<uint8_t> raw((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    if (raw.size() < 44 || std::memcmp(raw.data(), "RIFF", 4) != 0 || std::memcmp(raw.data() + 8, "WAVE", 4) != 0) {
        err = "Input is not a valid RIFF/WAVE file.";
        return false;
    }

    uint16_t fmt_tag = 0;
    uint16_t bits_per_sample = 0;
    const uint8_t* data_ptr = nullptr;
    uint32_t data_size = 0;

    size_t pos = 12;
    while (pos + 8 <= raw.size()) {
        const uint8_t* cid = raw.data() + pos;
        uint32_t csize = ReadU32(raw.data() + pos + 4);
        pos += 8;
        if (pos + csize > raw.size()) break;

        if (std::memcmp(cid, "fmt ", 4) == 0 && csize >= 16) {
            fmt_tag = ReadU16(raw.data() + pos);
            wav.channels = ReadU16(raw.data() + pos + 2);
            wav.sample_rate = ReadU32(raw.data() + pos + 4);
            bits_per_sample = ReadU16(raw.data() + pos + 14);
            if (fmt_tag == 0xFFFE && csize >= 40) {
                fmt_tag = ReadU16(raw.data() + pos + 24);
            }
        } else if (std::memcmp(cid, "data", 4) == 0) {
            data_ptr = raw.data() + pos;
            data_size = csize;
        }
        pos += csize + (csize & 1U);
    }

    if (wav.channels == 0 || wav.sample_rate == 0 || data_ptr == nullptr || data_size == 0) {
        err = "WAV missing fmt or data chunk.";
        return false;
    }

    if (fmt_tag == 1 && bits_per_sample == 16) {
        size_t count = data_size / 2;
        wav.samples.resize(count);
        for (size_t i = 0; i < count; ++i) {
            wav.samples[i] = static_cast<int16_t>(ReadU16(data_ptr + i * 2));
        }
    } else if (fmt_tag == 1 && bits_per_sample == 24) {
        size_t count = data_size / 3;
        wav.samples.resize(count);
        for (size_t i = 0; i < count; ++i) {
            int32_t s = (static_cast<int32_t>(data_ptr[i * 3 + 2]) << 24) |
                        (static_cast<int32_t>(data_ptr[i * 3 + 1]) << 16) |
                        (static_cast<int32_t>(data_ptr[i * 3]) << 8);
            wav.samples[i] = static_cast<int16_t>(s >> 16);
        }
    } else if (fmt_tag == 3 && bits_per_sample == 32) {
        size_t count = data_size / 4;
        wav.samples.resize(count);
        for (size_t i = 0; i < count; ++i) {
            float fv = 0.0f;
            std::memcpy(&fv, data_ptr + i * 4, 4);
            fv = std::clamp(fv, -1.0f, 1.0f);
            wav.samples[i] = static_cast<int16_t>(fv * 32767.0f);
        }
    } else {
        err = "Unsupported WAV format (expected 16/24-bit PCM or 32-bit float).";
        return false;
    }
    return true;
}

std::vector<uint8_t> EncodeWwisePcmWem(const WavPcm& wav) {
    uint32_t data_bytes = static_cast<uint32_t>(wav.samples.size() * 2);
    uint16_t block_align = static_cast<uint16_t>(wav.channels * 2);
    uint32_t avg_bytes = wav.sample_rate * block_align;

    std::vector<uint8_t> out;
    out.reserve(44 + data_bytes);

    // RIFF header
    out.insert(out.end(), {'R', 'I', 'F', 'F'});
    WriteU32(out, 36 + data_bytes);
    out.insert(out.end(), {'W', 'A', 'V', 'E'});

    // fmt chunk (16-byte standard PCM, natively supported by Wwise)
    out.insert(out.end(), {'f', 'm', 't', ' '});
    WriteU32(out, 16);
    WriteU16(out, 0x0001); // WAVE_FORMAT_PCM
    WriteU16(out, wav.channels);
    WriteU32(out, wav.sample_rate);
    WriteU32(out, avg_bytes);
    WriteU16(out, block_align);
    WriteU16(out, 16);

    // data chunk
    out.insert(out.end(), {'d', 'a', 't', 'a'});
    WriteU32(out, data_bytes);
    for (int16_t s : wav.samples) {
        WriteU16(out, static_cast<uint16_t>(s));
    }
    return out;
}

uint8_t EncodeImaNibble(int16_t sample, int& predictor, int& step_index) {
    int step = kImaStepTable[step_index];
    int diff = static_cast<int>(sample) - predictor;
    uint8_t nibble = 0;
    if (diff < 0) {
        nibble = 8;
        diff = -diff;
    }
    int delta = step >> 3;
    if (diff >= step) { nibble |= 4; diff -= step; delta += step; }
    if (diff >= (step >> 1)) { nibble |= 2; diff -= (step >> 1); delta += (step >> 1); }
    if (diff >= (step >> 2)) { nibble |= 1; delta += (step >> 2); }

    if (nibble & 8) predictor -= delta;
    else predictor += delta;
    predictor = std::clamp(predictor, -32768, 32767);

    step_index = std::clamp(step_index + kImaIndexTable[nibble & 0xF], 0, 88);
    return nibble;
}

std::vector<uint8_t> EncodeWwiseAdpcmWem(const WavPcm& wav) {
    // Wwise IMA ADPCM: 36 bytes per channel per block (4-byte header + 32 bytes = 64 nibbles = 65 samples/block)
    constexpr size_t kSamplesPerBlock = 65;
    constexpr size_t kBytesPerChannelBlock = 36;
    size_t ch_count = wav.channels;
    size_t total_frames = wav.samples.size() / ch_count;
    size_t num_blocks = (total_frames + kSamplesPerBlock - 1) / kSamplesPerBlock;
    if (num_blocks == 0) num_blocks = 1;

    uint16_t block_align = static_cast<uint16_t>(kBytesPerChannelBlock * ch_count);
    uint32_t data_bytes = static_cast<uint32_t>(num_blocks * block_align);
    uint32_t avg_bytes = static_cast<uint32_t>((wav.sample_rate * block_align) / kSamplesPerBlock);

    std::vector<uint8_t> out;
    out.reserve(52 + data_bytes);

    out.insert(out.end(), {'R', 'I', 'F', 'F'});
    WriteU32(out, 44 + data_bytes);
    out.insert(out.end(), {'W', 'A', 'V', 'E'});

    // Wwise IMA ADPCM fmt (24 bytes)
    out.insert(out.end(), {'f', 'm', 't', ' '});
    WriteU32(out, 24);
    WriteU16(out, 0x0002); // Wwise ADPCM
    WriteU16(out, wav.channels);
    WriteU32(out, wav.sample_rate);
    WriteU32(out, avg_bytes);
    WriteU16(out, block_align);
    WriteU16(out, 4);      // bits per sample
    WriteU16(out, 6);      // cbSize
    WriteU16(out, static_cast<uint16_t>(kSamplesPerBlock));
    WriteU32(out, ch_count == 1 ? 0x04U : 0x03U); // dwChannelMask

    out.insert(out.end(), {'d', 'a', 't', 'a'});
    WriteU32(out, data_bytes);

    std::vector<int> step_idx(ch_count, 0);
    for (size_t b = 0; b < num_blocks; ++b) {
        size_t base_frame = b * kSamplesPerBlock;
        for (size_t ch = 0; ch < ch_count; ++ch) {
            auto get_sample = [&](size_t offset) -> int16_t {
                size_t f = base_frame + offset;
                return f < total_frames ? wav.samples[f * ch_count + ch] : 0;
            };
            int predictor = get_sample(0);
            int sidx = step_idx[ch];
            WriteU16(out, static_cast<uint16_t>(static_cast<int16_t>(predictor)));
            out.push_back(static_cast<uint8_t>(sidx));
            out.push_back(0);

            for (size_t i = 1; i < kSamplesPerBlock; i += 2) {
                uint8_t n0 = EncodeImaNibble(get_sample(i), predictor, sidx);
                uint8_t n1 = EncodeImaNibble(get_sample(i + 1), predictor, sidx);
                out.push_back(static_cast<uint8_t>((n1 << 4) | n0));
            }
            step_idx[ch] = sidx;
        }
    }
    return out;
}

} // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "orion_wav2wem (MIT Open-Source) - WAV to Wwise .WEM encoder\n"
                  << "Usage: wav2wem <input.wav> [-o <output.wem>] [-q <0..10>] [--codec pcm|adpcm]\n";
        return 1;
    }

    fs::path input_path = argv[1];
    fs::path output_path = input_path;
    output_path.replace_extension(".wem");
    std::string codec = "pcm";

    for (int i = 2; i < argc; ++i) {
        std::string arg = argv[i];
        if ((arg == "-o" || arg == "--output") && i + 1 < argc) {
            output_path = argv[++i];
        } else if ((arg == "-q" || arg == "--quality") && i + 1 < argc) {
            ++i; // accepted for CLI compatibility
        } else if (arg == "--codec" && i + 1 < argc) {
            codec = argv[++i];
        }
    }

    WavPcm wav;
    std::string err;
    if (!LoadWav(input_path, wav, err)) {
        std::cerr << "Error: " << err << "\n";
        return 1;
    }

    std::vector<uint8_t> wem = (codec == "adpcm") ? EncodeWwiseAdpcmWem(wav) : EncodeWwisePcmWem(wav);

    std::error_code ec;
    if (output_path.has_parent_path()) {
        fs::create_directories(output_path.parent_path(), ec);
    }
    std::ofstream out(output_path, std::ios::binary);
    if (!out.is_open()) {
        std::cerr << "Error: Failed to write output .WEM: " << output_path << "\n";
        return 1;
    }
    out.write(reinterpret_cast<const char*>(wem.data()), static_cast<std::streamsize>(wem.size()));
    if (!out.good()) {
        std::cerr << "Error: I/O error writing .WEM: " << output_path << "\n";
        return 1;
    }

    std::cout << "[orion_wav2wem] Encoded " << input_path.filename().string()
              << " -> " << output_path.filename().string()
              << " (" << wem.size() << " bytes, " << wav.sample_rate << "Hz, "
              << wav.channels << "ch, codec=" << codec << ")\n";
    return 0;
}
