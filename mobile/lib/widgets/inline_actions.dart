import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../l10n.dart';
import '../pdf_picker.dart';
import '../state.dart';
import 'onboarding.dart' show ChoiceGrid, ChoiceOption, collateTr;

/// Small actions that appear inside an answer when the server needs something from the student
/// before it can answer (mirrors the web's `InlineActions.tsx`): the program and entry term, or
/// the course history. Both use the same endpoints as the profile and the onboarding and then
/// ask the original question again, so the student never leaves the chat or retypes anything.
/// Plain UI over existing endpoints: no model call.
///
/// [done], when set, is the confirmation already shown for this answer (kept on the chat turn so
/// it survives the list recycling the card); [onDone] receives that confirmation.

/// Program, then entry term: `GET /curricula/` → `PUT /users/{u}/profile`.
class ProfileSetupCard extends StatefulWidget {
  const ProfileSetupCard({super.key, required this.onDone, this.done});
  final ValueChanged<String> onDone;
  final String? done;

  @override
  State<ProfileSetupCard> createState() => _ProfileSetupCardState();
}

class _ProfileSetupCardState extends State<ProfileSetupCard> {
  List<Curriculum>? _rows;
  bool _loadFailed = false;
  String? _program;
  bool _saving = false;
  bool _saveFailed = false;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started && widget.done == null) {
      _started = true;
      _load();
    }
  }

  Future<void> _load() async {
    final app = AppScope.of(context);
    try {
      final rows = await app.api.curricula();
      if (mounted) setState(() => _rows = rows);
    } catch (error) {
      if (app.handleAuthFailure(error)) return;
      if (mounted) setState(() => _loadFailed = true);
    }
  }

  Future<void> _choose(Curriculum row) async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null || _saving) return;
    setState(() {
      _saving = true;
      _saveFailed = false;
    });
    try {
      await app.api.saveProfile(session.username, curriculum: row, setAcademicYear: false);
      app.academicDataChanged();
      widget.onDone(app.t('inlineProfileSaved'));
    } catch (error) {
      if (app.handleAuthFailure(error)) return;
      if (mounted) setState(() => _saveFailed = true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final done = widget.done;
    if (done != null) return _Confirmation(key: const Key('inline-profile-done'), text: done);
    if (_loadFailed) {
      return Padding(
        padding: const EdgeInsets.only(top: AdvisuSpace.s3),
        child: Text(app.t('onboardingLoadFailed'), style: AdvisuType.bodySm.copyWith(color: c.foregroundMuted)),
      );
    }
    final locale = app.locale;
    final rows = _rows;
    final Widget body;
    if (rows == null) {
      body = Row(
        children: [
          const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2)),
          const SizedBox(width: AdvisuSpace.s2),
          Text(app.t('loading'), style: AdvisuType.bodySm.copyWith(color: c.foregroundMuted)),
        ],
      );
    } else if (_program == null) {
      final programs = <String, String>{};
      for (final row in rows) {
        programs.putIfAbsent(row.program, () => programDisplayName(locale, row.program, row.programName));
      }
      final list = programs.entries.toList()..sort((a, b) => collateTr(a.value).compareTo(collateTr(b.value)));
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(app.t('onboardingAskProgram'), style: AdvisuType.bodySm.copyWith(color: c.foreground, fontWeight: FontWeight.w600)),
          const SizedBox(height: AdvisuSpace.s2),
          ChoiceGrid(
            key: const Key('inline-program-options'),
            indent: 0,
            children: [
              for (final entry in list)
                ChoiceOption(
                  key: Key('inline-program-${entry.key}'),
                  badge: entry.key,
                  label: entry.value,
                  stacked: true,
                  onTap: () => setState(() => _program = entry.key),
                ),
            ],
          ),
        ],
      );
    } else {
      final terms = rows.where((row) => row.program == _program).toList()..sort((a, b) => b.term.compareTo(a.term));
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  app.t('onboardingAskTerm'),
                  style: AdvisuType.bodySm.copyWith(color: c.foreground, fontWeight: FontWeight.w600),
                ),
              ),
              TextButton(
                key: const Key('inline-change-program'),
                onPressed: _saving ? null : () => setState(() => _program = null),
                child: Text(app.t('inlineChangeProgram')),
              ),
            ],
          ),
          const SizedBox(height: AdvisuSpace.s1),
          ChoiceGrid(
            key: const Key('inline-term-options'),
            indent: 0,
            children: [
              for (final row in terms)
                ChoiceOption(
                  key: Key('inline-term-${row.term}'),
                  label: termDisplayLabel(locale, row.label),
                  centered: true,
                  tabular: true,
                  onTap: _saving ? null : () => _choose(row),
                ),
            ],
          ),
          if (_saving) ...[
            const SizedBox(height: AdvisuSpace.s2),
            Text(app.t('onboardingSaving'), style: AdvisuType.bodySm.copyWith(color: c.foregroundMuted)),
          ],
          if (_saveFailed) ...[
            const SizedBox(height: AdvisuSpace.s2),
            Text(app.t('onboardingSaveFailed'), style: AdvisuType.bodySm.copyWith(color: c.dangerEmphasis)),
          ],
        ],
      );
    }
    return _Panel(key: const Key('inline-profile'), child: body);
  }
}

/// "Upload your transcript (PDF)" plus the hint that the courses can be pasted into the chat:
/// `POST /users/{u}/transcript`, the same upload as the onboarding and the Courses tab.
class CourseHistoryCard extends StatefulWidget {
  const CourseHistoryCard({super.key, required this.onDone, this.done});
  final ValueChanged<String> onDone;
  final String? done;

  @override
  State<CourseHistoryCard> createState() => _CourseHistoryCardState();
}

class _CourseHistoryCardState extends State<CourseHistoryCard> {
  bool _reading = false;
  String? _failure;

  Future<void> _attach() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null || _reading) return;
    PickedFile? picked;
    try {
      picked = await app.pickPdf();
    } catch (_) {
      // A picker the platform could not open is the same as a cancelled one.
    }
    if (picked == null || !mounted) return;
    final file = picked;
    setState(() {
      _reading = true;
      _failure = null;
    });
    try {
      final result = await app.api.uploadTranscript(session.username, filename: file.name, bytes: file.bytes);
      app.academicDataChanged();
      widget.onDone(app.t('onboardingTranscriptDone', {'count': result.matched.length}));
    } on ApiException catch (error) {
      if (app.handleAuthFailure(error)) return;
      final message = error.message == 'Request failed' ? app.t('error') : error.message;
      if (mounted) setState(() => _failure = app.t('onboardingTranscriptFailed', {'message': _sentence(message)}));
    } catch (_) {
      if (mounted) setState(() => _failure = app.t('onboardingTranscriptFailed', {'message': app.t('offline')}));
    } finally {
      if (mounted) setState(() => _reading = false);
    }
  }

  static String _sentence(String text) {
    final trimmed = text.trim();
    return trimmed.isEmpty || RegExp(r'[.!?…]$').hasMatch(trimmed) ? trimmed : '$trimmed.';
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final done = widget.done;
    if (done != null) return _Confirmation(key: const Key('inline-transcript-done'), text: done);
    return _Panel(
      key: const Key('inline-transcript'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          FilledButton.icon(
            key: const Key('inline-upload-transcript'),
            onPressed: _reading ? null : _attach,
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(48)),
            icon: _reading
                ? SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2, color: c.foregroundMuted))
                : const AdvisuIcon(AdvisuIcons.paperclip, size: AdvisuIconMetrics.sizeSm),
            label: Text(_reading ? app.t('onboardingReading') : app.t('inlineUploadTranscript')),
          ),
          const SizedBox(height: AdvisuSpace.s2),
          Text(
            app.t('inlinePasteHint'),
            textAlign: TextAlign.center,
            style: AdvisuType.caption.copyWith(color: c.foregroundMuted),
          ),
          if (_failure != null) ...[
            const SizedBox(height: AdvisuSpace.s2),
            Text(_failure!, style: AdvisuType.bodySm.copyWith(color: c.dangerEmphasis)),
          ],
        ],
      ),
    );
  }
}

/// The quiet tinted panel the inline actions sit in, below the answer text.
class _Panel extends StatelessWidget {
  const _Panel({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Container(
      margin: const EdgeInsets.only(top: AdvisuSpace.s4),
      padding: const EdgeInsets.all(AdvisuSpace.s3),
      decoration: BoxDecoration(
        color: c.surfaceSunken.withValues(alpha: 0.5),
        borderRadius: BorderRadius.circular(AdvisuRadius.control),
        border: Border.all(color: c.border),
      ),
      child: child,
    );
  }
}

class _Confirmation extends StatelessWidget {
  const _Confirmation({super.key, required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Padding(
      padding: const EdgeInsets.only(top: AdvisuSpace.s3),
      child: Semantics(
        liveRegion: true,
        child: Row(
          children: [
            AdvisuIcon(AdvisuIcons.check, size: AdvisuIconMetrics.sizeSm, color: c.secondary),
            const SizedBox(width: AdvisuSpace.s2),
            Expanded(child: Text(text, style: AdvisuType.bodySm.copyWith(color: c.secondaryEmphasis))),
          ],
        ),
      ),
    );
  }
}
