#ifndef ASR_ACCELERATOR_PS_APP_VOICE_NAVIGATOR_REPEAT_CAPTURE_H_
#define ASR_ACCELERATOR_PS_APP_VOICE_NAVIGATOR_REPEAT_CAPTURE_H_

#include <array>
#include <functional>
#include <string>
#include <vector>

namespace asr::voice {

enum class CaptureDirective { kRecord, kFinish, kCancel };

class NavigatorRepeatCapture {
 public:
  explicit NavigatorRepeatCapture(std::string bundle);
  ~NavigatorRepeatCapture();

  NavigatorRepeatCapture(const NavigatorRepeatCapture&) = delete;
  NavigatorRepeatCapture& operator=(const NavigatorRepeatCapture&) = delete;

  bool Prepare(std::string* error);
  bool Capture(const std::function<CaptureDirective()>& directive,
               const std::function<void(const char*)>& state,
               const std::function<void(const std::vector<std::array<int, 2>>&)>& wave,
               std::string* transcript,
               std::string* error);

 private:
  struct Impl;
  Impl* impl_;
};

}  // namespace asr::voice

#endif  // ASR_ACCELERATOR_PS_APP_VOICE_NAVIGATOR_REPEAT_CAPTURE_H_
