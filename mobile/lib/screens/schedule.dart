import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';
import '../widgets/answer_view.dart';
import '../widgets/logo.dart';
import '../widgets/ui.dart';

/// The deterministic schedule planner, one tap away. The timetable is built by the backend's
/// schedule engine (no model call); this screen only asks for it and lays out the result.
class ScheduleScreen extends StatefulWidget {
  const ScheduleScreen({super.key});

  @override
  State<ScheduleScreen> createState() => _ScheduleScreenState();
}

class _ScheduleScreenState extends State<ScheduleScreen> {
  Answer? _answer;
  bool _busy = false;
  String? _error;

  Future<void> _build() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final answer = await app.api.ask(
        username: session.username,
        question: app.t('schedulePrompt'),
        sessionId: newSessionId(),
      );
      if (mounted) setState(() => _answer = answer);
    } on ApiException catch (error) {
      if (app.handleAuthFailure(error)) return;
      if (mounted) setState(() => _error = app.t(error.status == 429 ? 'limitReached' : 'error'));
    } catch (_) {
      if (mounted) setState(() => _error = app.t('offline'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final answer = _answer;
    final button = FilledButton(
      key: const Key('build-schedule'),
      onPressed: _busy ? null : _build,
      child: Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          _busy ? const ButtonSpinner() : AdvisuIcon(answer == null ? AdvisuIcons.spark : AdvisuIcons.reset, size: 20),
          const SizedBox(width: AdvisuSpace.s2),
          Flexible(child: Text(app.t(answer == null ? 'scheduleBuild' : 'scheduleRebuild'))),
        ],
      ),
    );
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: PageBody(
          children: [
            PageIntro(eyebrow: app.t('scheduleEyebrow'), title: app.t('scheduleTitle'), lede: app.t('scheduleLede')),
            AnimatedSwitcher(
              duration: Motion.of(context).fade(AdvisuMotion.base),
              child: answer == null
                  ? EmptyState(
                      key: const Key('schedule-empty'),
                      icon: AdvisuIcons.calendar,
                      title: app.t('scheduleEmpty'),
                      body: app.t('scheduleEmptyBody'),
                    )
                  : SurfaceCard(
                      key: const Key('schedule-result'),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              BrandMark(size: 24, thinking: _busy),
                              const SizedBox(width: AdvisuSpace.s2),
                              Text(
                                'adviSU',
                                style: AdvisuType.label.copyWith(color: c.foreground, fontWeight: FontWeight.w700),
                              ),
                              const SizedBox(width: AdvisuSpace.s2),
                              Expanded(
                                child: Align(
                                  alignment: AlignmentDirectional.centerEnd,
                                  child: answer.verified
                                      ? StatusChip(label: app.t('verified'), tone: Tone.success, icon: AdvisuIcons.shieldCheck)
                                      : const SizedBox.shrink(),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: AdvisuSpace.s3),
                          AnswerView(text: answer.text, answer: answer),
                        ],
                      ),
                    ),
            ),
            if (_error != null) ...[const SizedBox(height: AdvisuSpace.s4), InlineNotice(_error!)],
            const SizedBox(height: AdvisuSpace.s5),
            button,
            const SizedBox(height: AdvisuSpace.s3),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AdvisuIcon(AdvisuIcons.shieldCheck, size: AdvisuIconMetrics.sizeSm, color: c.secondaryEmphasis),
                const SizedBox(width: AdvisuSpace.s2),
                Flexible(
                  child: Text(app.t('deterministic'), style: AdvisuType.caption.copyWith(color: c.foregroundMuted)),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
