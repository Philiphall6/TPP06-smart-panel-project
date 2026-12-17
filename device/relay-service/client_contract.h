// Bounded, read-only ELF32 contract reader. No GPIO/socket/exec calls.
#pragma once
#include <array>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <elf.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace tpp06_service {
inline constexpr char SERVICE_CONTRACT[] = "TPP06_RELAY_SERVICE_V2:switch3";
inline constexpr char CLIENT_ACTIVE[] = "TPP06_RELAY_CLIENT_V2:linux_service:switch3:1";
inline constexpr char CLIENT_OBSERVER[] = "TPP06_RELAY_CLIENT_V2:linux_service:switch3:0";

inline bool read_at(int fd, uint64_t file_size, uint64_t offset, void *data, size_t size) {
  if (offset > file_size || size > file_size - offset) return false;
  size_t done = 0;
  unsigned interrupted = 0;
  while (done < size) {
    auto count = pread(fd, static_cast<char *>(data) + done, size - done, off_t(offset + done));
    if (count < 0 && errno == EINTR && ++interrupted <= 4) continue;
    if (count <= 0) return false;
    done += size_t(count);
  }
  return true;
}

inline bool client_contract_fd(int fd, uint64_t size) {
  if (size < sizeof(Elf32_Ehdr) || size > 128U * 1024 * 1024) return false;
  Elf32_Ehdr h{};
  const uint16_t endian = 1;
  if (*reinterpret_cast<const uint8_t *>(&endian) != 1 || !read_at(fd, size, 0, &h, sizeof(h)) ||
      std::memcmp(h.e_ident, ELFMAG, SELFMAG) || h.e_ident[EI_CLASS] != ELFCLASS32 ||
      h.e_ident[EI_DATA] != ELFDATA2LSB || h.e_ident[EI_VERSION] != EV_CURRENT ||
      h.e_version != EV_CURRENT || h.e_machine != EM_ARM || h.e_type != ET_EXEC ||
      (h.e_flags & 0xff000000U) != 0x05000000U || !(h.e_flags & 0x200U) || (h.e_flags & 0x400U) ||
      h.e_ehsize != sizeof(h) || h.e_phentsize != sizeof(Elf32_Phdr) || h.e_phnum == 0 || h.e_phnum > 128 ||
      h.e_shentsize != sizeof(Elf32_Shdr) || h.e_shnum == 0 || h.e_shnum > 512 || h.e_shstrndx >= h.e_shnum ||
      uint64_t(h.e_shoff) + uint64_t(h.e_shnum) * sizeof(Elf32_Shdr) > size) return false;
  bool entry = false;
  for (unsigned n = 0; n < h.e_phnum; ++n) {
    Elf32_Phdr p{};
    if (!read_at(fd, size, uint64_t(h.e_phoff) + n * sizeof(p), &p, sizeof(p)) ||
        p.p_type == PT_INTERP || p.p_type == PT_DYNAMIC) return false;
    if (p.p_type == PT_LOAD) {
      if (p.p_filesz > p.p_memsz || uint64_t(p.p_offset) + p.p_filesz > size) return false;
      entry |= (p.p_flags & PF_X) && h.e_entry >= p.p_vaddr && uint64_t(h.e_entry) < uint64_t(p.p_vaddr) + p.p_memsz;
    }
  }
  if (!entry) return false;
  Elf32_Shdr strings{};
  if (!read_at(fd, size, uint64_t(h.e_shoff) + h.e_shstrndx * sizeof(strings), &strings, sizeof(strings)) ||
      strings.sh_type != SHT_STRTAB || strings.sh_size == 0 || strings.sh_size > 32768) return false;
  std::array<char, 32768> names{};
  if (!read_at(fd, size, strings.sh_offset, names.data(), strings.sh_size)) return false;
  unsigned found = 0;
  for (unsigned n = 0; n < h.e_shnum; ++n) {
    Elf32_Shdr s{};
    if (!read_at(fd, size, uint64_t(h.e_shoff) + n * sizeof(s), &s, sizeof(s)) || s.sh_name >= strings.sh_size) return false;
    const char *name = names.data() + s.sh_name;
    if (std::memchr(name, 0, strings.sh_size - s.sh_name) == nullptr) return false;
    if (std::strcmp(name, ".tpp06.relay")) continue;
    if (++found != 1 || s.sh_type != SHT_PROGBITS || s.sh_flags != SHF_ALLOC || s.sh_size > 128) return false;
    std::array<char, 128> contract{};
    if (!read_at(fd, size, s.sh_offset, contract.data(), s.sh_size)) return false;
    if (!((s.sh_size == sizeof(CLIENT_ACTIVE) && !std::memcmp(contract.data(), CLIENT_ACTIVE, sizeof(CLIENT_ACTIVE))) ||
          (s.sh_size == sizeof(CLIENT_OBSERVER) && !std::memcmp(contract.data(), CLIENT_OBSERVER, sizeof(CLIENT_OBSERVER))))) return false;
  }
  return found == 1;
}

inline bool check_client_contract(const char *path) {
  int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
  if (fd < 0) return false;
  struct stat st{};
  bool valid = fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_nlink == 1 &&
               st.st_size >= 0 && client_contract_fd(fd, uint64_t(st.st_size));
  close(fd);
  return valid;
}
} // namespace tpp06_service
