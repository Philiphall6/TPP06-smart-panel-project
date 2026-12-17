#pragma once
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <sys/syscall.h>
#include <unistd.h>

namespace esphome::tpp06_local_relays {
// Some statically linked libcs implement opendir using metadata syscalls that
// Linux 4.4 does not provide. Fall back ONLY on ENOSYS, never on a permission or
// I/O error. An unreadable/partial directory is not evidence that GPIOs are free.
class ProcDirectory {
 public:
  ProcDirectory() = default;
  ProcDirectory(const ProcDirectory &) = delete;
  ProcDirectory &operator=(const ProcDirectory &) = delete;
  ~ProcDirectory() {
    if (directory_) closedir(directory_);
    if (fd_ >= 0) close(fd_);
  }
  bool open() {
    directory_ = opendir("/proc");
    if (directory_) return true;
    error_ = errno;
    return error_ == ENOSYS && open_raw_();
  }
  int error() const { return error_; }
  const char *next() {
    if (directory_) {
      errno = 0;
      auto *entry = readdir(directory_);
      if (entry) return entry->d_name;
      error_ = errno;
      if (error_ != ENOSYS) return nullptr;
      // Restart from the beginning with raw syscalls. Rechecking processes is
      // harmless; skipping entries after a failed libc read would be unsafe.
      closedir(directory_);
      directory_ = nullptr;
      if (!open_raw_()) return nullptr;
    }
    if (error_ || fd_ < 0) return nullptr;
    if (offset_ == count_) {
      if (++batches_ > 4096) { error_ = EOVERFLOW; return nullptr; }
      long result = -1;
      for (unsigned attempt = 0; attempt < 3; ++attempt) {
        result = read_raw_();
        if (result >= 0 || errno != EINTR) break;
      }
      if (result < 0) { error_ = errno; return nullptr; }
      if (result == 0) return nullptr;
      if (static_cast<size_t>(result) > sizeof(buffer_)) { error_ = EIO; return nullptr; }
      offset_ = 0;
      count_ = static_cast<size_t>(result);
    }
    const size_t length_offset = wide_ ? 16 : 2 * sizeof(unsigned long);
    const size_t name_offset = length_offset + sizeof(uint16_t) + (wide_ ? 1 : 0);
    const size_t remaining = count_ - offset_;
    if (remaining <= name_offset) { error_ = EIO; return nullptr; }
    uint16_t length;
    std::memcpy(&length, buffer_ + offset_ + length_offset, sizeof(length));
    // Legacy getdents stores d_type in the last byte, not before d_name.
    const size_t reserved = wide_ ? 0 : 1;
    if (length <= name_offset + reserved || length > remaining) { error_ = EIO; return nullptr; }
    const char *name = buffer_ + offset_ + name_offset;
    const size_t capacity = length - name_offset - reserved;
    const void *end = std::memchr(name, '\0', capacity);
    if (!end || name[0] == '\0' || static_cast<const char *>(end) - name > 255) {
      error_ = EIO; return nullptr;
    }
    offset_ += length;
    return name;
  }

 private:
  bool open_raw_() {
    for (unsigned attempt = 0; attempt < 3; ++attempt) {
      fd_ = ::open("/proc", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
      if (fd_ >= 0 || errno != EINTR) break;
    }
    error_ = fd_ < 0 ? errno : 0;
    return fd_ >= 0;
  }
  long read_raw_() {
#ifdef SYS_getdents64
    if (wide_) {
      const long result = syscall(SYS_getdents64, fd_, buffer_, sizeof(buffer_));
      if (result >= 0 || errno != ENOSYS) return result;
      wide_ = false;
    }
#else
    wide_ = false;
#endif
#ifdef SYS_getdents
    return syscall(SYS_getdents, fd_, buffer_, sizeof(buffer_));
#else
    errno = ENOSYS;
    return -1;
#endif
  }
  DIR *directory_{nullptr};
  int fd_{-1}, error_{0};
  bool wide_{true};
  size_t offset_{0}, count_{0}, batches_{0};
  alignas(uint64_t) char buffer_[4096]{};
};
}  // namespace esphome::tpp06_local_relays
