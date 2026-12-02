#include "voice_mode_controller.h"

#include <cstdlib>
#include <iostream>

namespace {
using namespace asr::voice;

void Check(bool condition, const char* message) {
  if (!condition) {
    std::cerr << "VOICE MODE: " << message << '\n';
    std::exit(1);
  }
}

void Accept(Status status, const char* message) {
  if (status != Status::kAccepted)
    std::cerr << "Unexpected status " << static_cast<unsigned>(status) << '\n';
  Check(status == Status::kAccepted, message);
}

Action Take(VoiceModeController& controller, ActionKind kind, const char* message) {
  const auto action = controller.TakeNextAction();
  if (action && action->kind != kind)
    std::cerr << "Unexpected action " << static_cast<unsigned>(action->kind) << '\n';
  Check(action && action->kind == kind, message);
  return *action;
}

void Boot(VoiceModeController& controller) {
  Accept(controller.Boot(), "BOOT rejected");
  Check(controller.RequestSpeak("hello").status != Status::kAccepted,
        "BOOT accepted application work");
  const auto asr = Take(controller, ActionKind::kInitAsr, "BOOT did not initialize ASR first");
  Check(!controller.TakeNextAction(), "BOOT issued overlapping initialization");
  Accept(controller.ReportBootInit(asr.owner_token, true), "ASR init completion");
  const auto tts = Take(controller, ActionKind::kInitTts, "BOOT did not initialize TTS next");
  Accept(controller.ReportBootInit(tts.owner_token, true), "TTS init completion");
  Check(controller.QueryState().mode == Mode::kReady &&
            controller.QueryState().compute_owner == Owner::kNone &&
            !controller.TakeNextAction(), "BOOT waited for nonexistent output quiescence");
}

Action StartAsr(VoiceModeController& controller, const AsrSession& session) {
  Accept(controller.RequestStartAsr(session, "finite"), "ASR start rejected");
  const auto asr = Take(controller, ActionKind::kStartAsr, "ASR start action missing");
  Accept(controller.ReportAsrStarted(asr.owner_token, true), "ASR did not become active");
  return asr;
}

OutputDrainEvidence CompleteOutput(uint64_t physical_frames) {
  OutputDrainEvidence evidence;
  evidence.backend_observed = true;
  evidence.dma_no_further_read = true;
  evidence.fifo_empty = true;
  evidence.final_frame_observed = true;
  evidence.guard_elapsed = true;
  evidence.callbacks_released = true;
  evidence.physical_frames_sent = physical_frames;
  return evidence;
}

void CancelActions(VoiceModeController& controller, bool expect_output) {
  bool model = false;
  bool output = false;
  while (const auto action = controller.TakeNextAction()) {
    if (action->kind == ActionKind::kCancelTts && !model) model = true;
    else if (action->kind == ActionKind::kCancelOutput && !output) output = true;
    else Check(false, "extra owner action escaped the cancellation fence");
  }
  Check(model && output == expect_output, "cancellation did not reach the granted owners");
}

void RoundTrip() {
  VoiceModeController controller(17);
  Boot(controller);
  const AsrSession session{1, 2, 3};
  const auto asr = StartAsr(controller, session);
  Check(controller.RequestSpeak("first").status != Status::kAccepted,
        "speak during ASR accepted without session binding");
  const auto submission = controller.RequestSpeak("first", session);
  Accept(submission.status, "correctly bound speak was rejected");
  Check(controller.RequestSpeak("another", session).status != Status::kAccepted,
        "second waiting TTS request was admitted during ASR");
  Check(!controller.TakeNextAction(), "waiting TTS tried to interrupt finite ASR");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kSourceEof), "natural EOF");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kFinalHandled), "ASR final");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kModelQuiescent), "ASR model proof");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kQueueSafe), "ASR software queue proof");
  if (const auto drain = controller.TakeNextAction())
    Check(drain->kind == ActionKind::kDrainAsr, "premature TTS grant before DMA safety");
  Check(controller.QueryState().compute_owner == Owner::kAsr && !controller.TakeNextAction(),
        "EOF/final inferred DMA completion");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kDmaSafe), "ASR DMA proof");

  const auto prepare = Take(controller, ActionKind::kPrepareTts, "TTS preparation not dispatched");
  Check(prepare.request == submission.request && prepare.text == "first" &&
            controller.QueryState().compute_owner == Owner::kTts, "TTS owner or identity mismatch");
  Accept(controller.ReportTtsPlanReady(prepare.owner_token, 2), "complete TTS plan rejected");
  const auto output = Take(controller, ActionKind::kConfigureOutput, "M11 configure action");
  Check(!controller.TakeNextAction(), "Generate started before output plan binding");
  Accept(controller.ReportOutputConfigured(output.owner_token), "M11 configured event");
  for (uint32_t sequence = 0; sequence < 2; ++sequence) {
    const auto generate = Take(controller, ActionKind::kGenerateSegment, "generation action missing");
    Check(generate.segment_seq == sequence && generate.borrow_token.valid(), "bad compute borrow");
    Accept(controller.ReportSegmentGenerated(generate.borrow_token, sequence, true),
           "matching Generate completion rejected");
    const auto handoff = Take(controller, ActionKind::kPublishSegment, "audio handoff not available");
    Check(handoff.segment_seq == sequence && !controller.TakeNextAction(),
          "handoff was treated as an enqueue or acknowledgement");
    if (sequence == 1) {
      Accept(controller.ReportModelQuiescent(prepare.owner_token),
             "model proof waited for final output enqueue");
      Check(controller.TerminalRecords().empty() && controller.QueryState().compute_owner == Owner::kTts,
            "MODEL_QUIESCENT released the whole TTS mode");
    }
    Accept(controller.ReportOutputEnqueued(handoff.handoff_serial, submission.request, sequence,
                                           true, 10 + sequence * 10, true),
           "output enqueue evidence rejected");
    if (sequence == 0) {
      Check(!controller.TakeNextAction(), "enqueue enabled next Generate before physical ACK");
      Check(controller.ReportSegmentSent(output.owner_token, submission.request, sequence,
                                         {false, true, 60}) != Status::kAccepted,
            "non-physical ACK advanced segment");
      Accept(controller.ReportSegmentSent(output.owner_token, submission.request, sequence,
                                          {true, true, 60}), "actual non-last send was rejected");
    }
  }
  Take(controller, ActionKind::kFinishInput, "final enqueue did not produce EOF");
  Check(controller.QueryState().frames_enqueued == 30 && !controller.TakeNextAction(),
        "duplicate EOF or wrong native frame accounting");
  Accept(controller.ReportOutputQuiescent(output.owner_token, CompleteOutput(140)), "real drain");
  const auto terminal = controller.TerminalRecords();
  Check(terminal.size() == 1 && terminal[0].terminal == Terminal::kDone &&
            terminal[0].frames_sent == 140 && controller.QueryState().mode == Mode::kReady &&
            !controller.TakeNextAction(), "terminal reused native frames or restarted ASR");
  Check(controller.RequestStartAsr(session, "finite") != Status::kAccepted,
        "a completed ASR capture generation was accepted again");
  const auto fresh = StartAsr(controller, {2, 3, 4});
  Check(controller.ReportAsrFact(asr.owner_token, AsrFact::kDmaSafe) != Status::kAccepted &&
            fresh.asr_session.capture_epoch == 3, "stale ASR proof affected new epoch");
}

void CancelAndCapacity() {
  VoiceModeController controller(18);
  Boot(controller);
  for (const auto& invalid : {std::string(" "), std::string(1, '\0'),
                              std::string(1, '\xFF'), std::string(201, 'a')}) {
    Check(controller.RequestSpeak(invalid).status != Status::kAccepted &&
              controller.QueryState().mode == Mode::kReady,
          "invalid UTF-8 or text limit consumed a request slot");
  }
  const auto active = controller.RequestSpeak("a");
  const auto pending = controller.RequestSpeak("b");
  Accept(active.status, "active admission");
  Accept(pending.status, "pending admission");
  Check(controller.RequestSpeak("c").status != Status::kAccepted, "third request admitted");
  Accept(controller.RequestCancel(pending.request), "pending cancellation");
  Check(controller.QueryState().active_request == active.request,
        "pending cancellation invalidated active generation");
  Accept(controller.RequestCancel(active.request), "cancel before any owner grant");
  Check(!controller.TakeNextAction() && controller.QueryState().mode == Mode::kReady &&
            controller.TerminalRecords().size() == 2,
        "never-started owner branch did not finish safely");
  Check(controller.RequestSpeak("c").status != Status::kAccepted,
        "unacknowledged terminal reservation overwritten");
  Accept(controller.ReportTerminalDelivered(pending.request), "terminal delivery");
  Accept(controller.RequestSpeak("c").status, "terminal reservation was not released");
}

void CancellationFence() {
  VoiceModeController controller(19);
  Boot(controller);
  const auto request = controller.RequestSpeak("a");
  Accept(request.status, "cancel-race request");
  const auto model = Take(controller, ActionKind::kPrepareTts, "cancel-race owner grant");
  Accept(controller.ReportTtsPlanReady(model.owner_token, 1), "cancel-race plan");
  const auto output = Take(controller, ActionKind::kConfigureOutput, "cancel-race output grant");
  Accept(controller.ReportOutputConfigured(output.owner_token), "cancel-race output configured");
  const auto generate = Take(controller, ActionKind::kGenerateSegment, "cancel-race Run borrow");
  Check(controller.ReportModelQuiescent(model.owner_token) != Status::kAccepted,
        "model claimed quiescence during outstanding Run");
  Accept(controller.RequestCancel(request.request), "cancel during Run");
  CancelActions(controller, true);
  auto zero = CompleteOutput(0);
  zero.final_frame_observed = false;
  zero.no_frames_submitted = true;
  zero.no_route_or_dma_action = true;
  zero.prior_silence_still_valid = true;
  Accept(controller.ReportOutputQuiescent(output.owner_token, zero),
         "output safety proof waited for Run to return");
  Check(controller.TerminalRecords().empty() && controller.QueryState().compute_owner == Owner::kTts,
        "output safe incorrectly implied model safe");
  controller.ReportSegmentGenerated(generate.borrow_token, 0, true);
  Check(!controller.TakeNextAction(), "cancelled Run published late PCM");
  Accept(controller.ReportModelQuiescent(model.owner_token), "cancelled owner model proof");
  const auto terminal = controller.TerminalRecords();
  Check(terminal.size() == 1 && terminal[0].terminal == Terminal::kCancelled &&
            terminal[0].frames_sent == 0 && controller.QueryState().mode == Mode::kReady,
        "wrong cancelled terminal");
}

void DeadlineFencesWork() {
  VoiceModeController controller(20);
  Boot(controller);
  const auto request = controller.RequestSpeak("a");
  Accept(request.status, "timeout request");
  const auto model = Take(controller, ActionKind::kPrepareTts, "timeout active grant");
  Check(controller.ReportTimeout(OwnerToken{}) != Status::kAccepted &&
            controller.QueryState().mode == Mode::kTtsPreparing,
        "unknown timeout caused active failure");
  controller.ReportTimeout(model.owner_token);
  Check(controller.QueryState().mode == Mode::kFault && controller.TerminalRecords().empty(),
        "timeout was counted as owner quiescence");
  Check(controller.ReportTtsPlanReady(model.owner_token, 1) != Status::kAccepted &&
            controller.RequestStartAsr({1, 1, 1}, "finite") != Status::kAccepted &&
            controller.RequestSpeak("b").status != Status::kAccepted,
        "timeout allowed late plan or new business");
  CancelActions(controller, false);
  Accept(controller.ReportModelQuiescent(model.owner_token), "actual model proof after timeout");
  Check(controller.QueryState().mode == Mode::kFault, "late safe evidence cleared fault");
}

void LatePlanFailureCannotChangeOutcome() {
  VoiceModeController controller(24);
  Boot(controller);
  const auto request = controller.RequestSpeak("a");
  Accept(request.status, "late-plan test request");
  const auto model = Take(controller, ActionKind::kPrepareTts, "late-plan model grant");
  Accept(controller.RequestCancel(request.request), "cancel before plan completion");
  Check(controller.ReportTtsPlanFailed(model.owner_token) != Status::kAccepted,
        "late plan failure accepted after cancel");
  CancelActions(controller, false);
  Accept(controller.ReportModelQuiescent(model.owner_token), "late-plan model proof");
  Check(controller.TerminalRecords().size() == 1 &&
            controller.TerminalRecords().front().terminal == Terminal::kCancelled,
        "late plan failure overwrote cancellation");
  Accept(controller.RequestSpeak("b").status, "next plan request");
  const auto next = Take(controller, ActionKind::kPrepareTts, "next model grant");
  Accept(controller.ReportTtsPlanReady(next.owner_token, 1), "next successful plan");
  Check(controller.ReportTtsPlanFailed(next.owner_token) != Status::kAccepted,
        "duplicate plan result overrode plan success");
  Take(controller, ActionKind::kConfigureOutput, "successful plan lost output eligibility");
}

void PublishedPrefixSurvivesCancel() {
  VoiceModeController controller(21);
  Boot(controller);
  const auto request = controller.RequestSpeak("a");
  Accept(request.status, "published-prefix request");
  const auto model = Take(controller, ActionKind::kPrepareTts, "published-prefix grant");
  Accept(controller.ReportTtsPlanReady(model.owner_token, 2), "published-prefix plan");
  const auto output = Take(controller, ActionKind::kConfigureOutput, "published-prefix output");
  Accept(controller.ReportOutputConfigured(output.owner_token), "published-prefix configured");
  const auto work = Take(controller, ActionKind::kGenerateSegment, "published-prefix generate");
  Accept(controller.ReportSegmentGenerated(work.borrow_token, 0, true), "first segment");
  const auto handoff = Take(controller, ActionKind::kPublishSegment, "published-prefix handoff");
  Accept(controller.ReportOutputEnqueued(handoff.handoff_serial, request.request, 0, true, 10, true),
         "published-prefix acceptance");
  Accept(controller.ReportSegmentSent(output.owner_token, request.request, 0, {true, true, 60}),
         "published-prefix frame evidence");
  Accept(controller.RequestCancel(request.request), "cancel after accepted output");
  CancelActions(controller, true);
  Accept(controller.ReportModelQuiescent(model.owner_token), "published-prefix model safe");
  Accept(controller.ReportOutputQuiescent(output.owner_token, CompleteOutput(60)),
         "published-prefix output safe");
  const auto records = controller.TerminalRecords();
  Check(records.size() == 1 && records.front().terminal == Terminal::kCancelled &&
            records.front().frames_sent == 60, "cancel erased the already sent prefix");
}

void HandoffMustReturnOnCancel() {
  VoiceModeController controller(23);
  Boot(controller);
  const auto request = controller.RequestSpeak("a");
  Accept(request.status, "handoff test request");
  const auto model = Take(controller, ActionKind::kPrepareTts, "handoff test model");
  Accept(controller.ReportTtsPlanReady(model.owner_token, 1), "handoff test plan");
  const auto output = Take(controller, ActionKind::kConfigureOutput, "handoff test output");
  Accept(controller.ReportOutputConfigured(output.owner_token), "handoff test configured");
  const auto work = Take(controller, ActionKind::kGenerateSegment, "handoff test Generate");
  Accept(controller.ReportSegmentGenerated(work.borrow_token, 0, true), "handoff test generated");
  const auto handoff = Take(controller, ActionKind::kPublishSegment, "handoff taken");
  Accept(controller.RequestCancel(request.request), "handoff fence");
  CancelActions(controller, true);
  Accept(controller.ReportModelQuiescent(model.owner_token), "handoff test model proof");
  auto zero = CompleteOutput(0);
  zero.final_frame_observed = false;
  zero.no_frames_submitted = true;
  zero.no_route_or_dma_action = true;
  zero.prior_silence_still_valid = true;
  Check(controller.ReportOutputQuiescent(output.owner_token, zero) != Status::kAccepted &&
            controller.TerminalRecords().empty(), "unreturned adapter handoff treated as safe");
  controller.ReportOutputEnqueued(handoff.handoff_serial, request.request, 0, false, 0, true);
  Check(!controller.TakeNextAction(), "cancelled handoff emitted normal EOF or generation");
  Accept(controller.ReportOutputQuiescent(output.owner_token, zero), "handoff return and drain");
  Check(controller.TerminalRecords().size() == 1 &&
            controller.TerminalRecords().front().terminal == Terminal::kCancelled,
        "returned handoff failed to settle cancellation");
}

void ShutdownWaitsForAsrAndResidents() {
  VoiceModeController controller(22);
  Boot(controller);
  const auto asr = StartAsr(controller, {1, 1, 1});
  Accept(controller.RequestShutdown(), "shutdown rejected");
  Check(controller.QueryState().mode == Mode::kStopping &&
            controller.QueryState().compute_owner == Owner::kAsr &&
            controller.RequestSpeak("a").status != Status::kAccepted, "shutdown opened work");
  if (const auto drain = controller.TakeNextAction())
    Check(drain->kind == ActionKind::kDrainAsr, "shutdown skipped finite drain");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kSourceEof), "shutdown source EOF");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kFinalHandled), "shutdown final");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kModelQuiescent), "shutdown model");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kQueueSafe), "shutdown queue");
  if (const auto drain = controller.TakeNextAction())
    Check(drain->kind == ActionKind::kDrainAsr, "shutdown destroyed a model before DMA safety");
  Check(!controller.TakeNextAction() && controller.QueryState().mode == Mode::kStopping,
        "shutdown inferred DMA quiescence");
  Accept(controller.ReportAsrFact(asr.owner_token, AsrFact::kDmaSafe), "shutdown DMA");
  const auto first = Take(controller, ActionKind::kShutdownOwner, "first resident shutdown");
  Check(!controller.TakeNextAction(), "resident shutdown overlapped a lifecycle borrow");
  Accept(controller.ReportShutdownOwner(first.owner_token, true), "first resident proof");
  const auto second = Take(controller, ActionKind::kShutdownOwner, "second resident shutdown");
  Check(first.owner != second.owner, "one resident was released twice");
  Accept(controller.ReportShutdownOwner(second.owner_token, true), "second resident proof");
  Check(controller.QueryState().mode == Mode::kStopped &&
            controller.QueryState().compute_owner == Owner::kNone, "safe shutdown incomplete");
}
}  // namespace

int main() {
  RoundTrip();
  CancelAndCapacity();
  CancellationFence();
  DeadlineFencesWork();
  LatePlanFailureCannotChangeOutcome();
  PublishedPrefixSurvivesCancel();
  HandoffMustReturnOnCancel();
  ShutdownWaitsForAsrAndResidents();
  std::cout << "PASS M9.V01 synthetic half-duplex control\n";
}
