# Included by the isolated P9 build in the pinned sherpa source tree.
set(TTS_ROOT "${CMAKE_CURRENT_LIST_DIR}/../../ps/app/tts")
option(ASR_TTS_BUILD_CONTRACT_TESTS "Build the P9 TTS engine contract test" OFF)
set(tts_source_lock "${CMAKE_CURRENT_LIST_DIR}/../../model/metadata/tts/candidate_sources.json")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${tts_source_lock}")
file(READ "${tts_source_lock}" tts_source_lock_json)
file(SHA256 "${tts_source_lock}" tts_source_lock_hash)
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/tts_source_lock.h"
     CONTENT [=[
#pragma once
inline constexpr char kTtsSourceLock[] = R"tts(@tts_source_lock_json@)tts";
inline constexpr char kTtsSourceLockHash[] = "@tts_source_lock_hash@";
]=] @ONLY)
add_library(tts_runtime STATIC
  "${TTS_ROOT}/tts_profile.cc"
  "${TTS_ROOT}/tts_engine.cc")
target_include_directories(tts_runtime PUBLIC "${TTS_ROOT}")
target_include_directories(tts_runtime PRIVATE "${ONNXRUNTIME_DIR}/include" "${CMAKE_CURRENT_BINARY_DIR}")
target_link_libraries(tts_runtime PUBLIC sherpa-onnx-c-api PRIVATE nlohmann_json::nlohmann_json onnxruntime)
add_executable(tts_demo "${TTS_ROOT}/tts_main.cc")
target_link_libraries(tts_demo PRIVATE tts_runtime nlohmann_json::nlohmann_json)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  find_package(Threads REQUIRED)
  set(VOICE_ROOT "${TTS_ROOT}/../voice")
  set(AUDIO_ROOT "${TTS_ROOT}/../audio")
  add_executable(navigator_voice_lab
    "${VOICE_ROOT}/navigator_voice_lab.cc"
    "${VOICE_ROOT}/voice_mode_controller.cc"
    "${AUDIO_ROOT}/navigator_playback.cc"
    "${AUDIO_ROOT}/playback_pcm.cc"
    "${AUDIO_ROOT}/stream_resampler.cc"
    "${CMAKE_CURRENT_SOURCE_DIR}/sherpa-onnx/csrc/resample.cc")
  target_compile_features(navigator_voice_lab PRIVATE cxx_std_17)
  target_include_directories(navigator_voice_lab PRIVATE "${AUDIO_ROOT}" "${TTS_ROOT}/../../include")
  target_link_libraries(navigator_voice_lab PRIVATE tts_runtime nlohmann_json::nlohmann_json Threads::Threads)
  add_executable(navigator_tts_serial
    "${TTS_ROOT}/../serial/navigator_tts_serial.cc"
    "${TTS_ROOT}/../serial/serial_transport.cc"
    "${VOICE_ROOT}/navigator_repeat_capture.cc"
    "${AUDIO_ROOT}/navigator_playback.cc"
    "${AUDIO_ROOT}/playback_pcm.cc"
    "${AUDIO_ROOT}/pcm_normalizer.cc"
    "${AUDIO_ROOT}/stream_resampler.cc"
    "${CMAKE_CURRENT_SOURCE_DIR}/sherpa-onnx/csrc/resample.cc")
  target_compile_features(navigator_tts_serial PRIVATE cxx_std_17)
  target_include_directories(navigator_tts_serial PRIVATE "${TTS_ROOT}/../serial" "${VOICE_ROOT}" "${AUDIO_ROOT}" "${TTS_ROOT}/../../include")
  target_link_libraries(navigator_tts_serial PRIVATE tts_runtime nlohmann_json::nlohmann_json Threads::Threads)
endif()
if(ASR_TTS_BUILD_CONTRACT_TESTS)
  add_executable(tts_engine_contract "${CMAKE_CURRENT_LIST_DIR}/../../tests/ps_only/tts/tts_engine_contract.cc")
  target_link_libraries(tts_engine_contract PRIVATE tts_runtime)
endif()
if(WIN32)
  target_link_libraries(tts_runtime PRIVATE bcrypt)
  # The upstream C API target exports this define as a public usage requirement.
  target_compile_options(tts_runtime PUBLIC -USHERPA_ONNX_BUILD_MAIN_LIB)
  enable_language(RC)
  set(tts_manifest "${CMAKE_CURRENT_BINARY_DIR}/tts_demo.exe.manifest")
  set(tts_resource "${CMAKE_CURRENT_BINARY_DIR}/tts_demo.rc")
  file(GENERATE OUTPUT "${tts_manifest}" CONTENT [=[<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="ASR.TtsDemo" version="1.0.0.0" processorArchitecture="*"/>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">UTF-8</activeCodePage>
    </windowsSettings>
  </application>
</assembly>
]=])
  file(GENERATE OUTPUT "${tts_resource}" CONTENT "1 24 \"${tts_manifest}\"\n")
  set_source_files_properties("${tts_resource}" PROPERTIES OBJECT_DEPENDS "${tts_manifest}")
  target_sources(tts_demo PRIVATE "${tts_resource}")
endif()
