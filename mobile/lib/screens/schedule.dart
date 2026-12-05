import 'package:flutter/material.dart';

import '../api.dart';
import '../state.dart';
import '../widgets/answer_view.dart';
import '../widgets/logo.dart';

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
      if (mounted) {
        setState(
          () => _error = app.t(error.status == 429 ? 'limitReached' : 'error'),
        );
      }
    } catch (_) {
      if (mounted) setState(() => _error = app.t('offline'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final theme = Theme.of(context);
    final answer = _answer;
    return Scaffold(
      appBar: AppBar(title: Text(app.t('scheduleTitle'))),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
        children: [
          if (answer == null)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Column(
                  children: [
                    Container(
                      width: 56,
                      height: 56,
                      decoration: BoxDecoration(
                        color: theme.colorScheme.primary.withValues(
                          alpha: 0.12,
                        ),
                        borderRadius: BorderRadius.circular(16),
                      ),
                      child: Icon(
                        Icons.calendar_month_rounded,
                        color: theme.colorScheme.primary,
                        size: 28,
                      ),
                    ),
                    const SizedBox(height: 14),
                    Text(
                      app.t('scheduleEmpty'),
                      style: theme.textTheme.titleLarge,
                    ),
                    const SizedBox(height: 6),
                    Text(
                      app.t('scheduleEmptyBody'),
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        color: theme.colorScheme.onSurfaceVariant,
                        height: 1.4,
                      ),
                    ),
                  ],
                ),
              ),
            )
          else
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: AnswerView(text: answer.text, answer: answer),
              ),
            ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(_error!, style: TextStyle(color: theme.colorScheme.error)),
          ],
          const SizedBox(height: 16),
          FilledButton.icon(
            key: const Key('build-schedule'),
            onPressed: _busy ? null : _build,
            icon: _busy
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: Colors.white,
                    ),
                  )
                : const Icon(Icons.auto_awesome_rounded),
            label: Text(
              app.t(answer == null ? 'scheduleBuild' : 'scheduleRebuild'),
            ),
          ),
          const SizedBox(height: 12),
          Center(child: Eyebrow(app.t('deterministic'))),
        ],
      ),
    );
  }
}
