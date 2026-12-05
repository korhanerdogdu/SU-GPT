import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../l10n.dart';
import '../pdf_picker.dart';
import '../state.dart';
import 'logo.dart';
import 'ui.dart';

/// First-run onboarding inside the chat, mirroring the web (`Onboarding.tsx`): three short
/// questions rendered as assistant turns with tappable answers. It is plain UI over existing
/// endpoints — no model call, nothing counted against the daily allowance, nothing stored beyond
/// what the profile and transcript endpoints already store. A question typed in the composer
/// leaves onboarding and starts the real chat (handled by the chat screen).
///
///   1. program      GET /curricula/                -> options
///   2. entry term   (rows of that program)         -> PUT /users/{u}/profile
///   3. transcript   POST /users/{u}/transcript     -> or "skip for now"
///   then three starter questions that send when tapped.
class ChatOnboarding extends StatefulWidget {
  const ChatOnboarding({
    super.key,
    required this.onSend,
    required this.onDismiss,
    this.disabled = false,
  });

  /// Sends a starter question through the normal chat path.
  final ValueChanged<String> onSend;

  /// "I'll do this later": the chat shows its regular empty state instead.
  final VoidCallback onDismiss;
  final bool disabled;

  @override
  State<ChatOnboarding> createState() => _ChatOnboardingState();
}

enum _Step { program, term, transcript, ready }

enum _Transcript { idle, reading, done, failed, skipped }

const _questionCount = 3;
const _unlisted = '__unlisted__';
const _starterIcons = [
  AdvisuIcons.audit,
  AdvisuIcons.calendar,
  AdvisuIcons.listCheck,
];

/// Avatar tile (36) plus its gap (12): options are indented to the bubble text on wide screens.
const _gutter = 48.0;

class _ChatOnboardingState extends State<ChatOnboarding> {
  final _scroll = ScrollController();
  List<Curriculum>? _rows;
  bool _loadFailed = false;
  _Step _step = _Step.program;
  String? _program;
  Curriculum? _term;
  bool _saving = false;
  bool _saveFailed = false;
  _Transcript _transcript = _Transcript.idle;
  String _fileName = '';
  int _courseCount = 0;
  String _failure = '';
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _load();
    }
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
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
    // No scroll here: the first question and the step header must stay in view.
  }

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      final end = _scroll.position.maxScrollExtent;
      final duration = Motion.of(context).moderate;
      if (duration == Duration.zero) {
        _scroll.jumpTo(end);
      } else {
        _scroll.animateTo(
          end,
          duration: duration,
          curve: AdvisuMotion.decelerate,
        );
      }
    });
  }

  void _go(VoidCallback change) {
    setState(change);
    _scrollToEnd();
  }

  Future<void> _chooseTerm(Curriculum row) async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    _go(() {
      _term = row;
      _saving = true;
      _saveFailed = false;
    });
    try {
      await app.api.saveProfile(
        session.username,
        curriculum: row,
        setAcademicYear: false,
      );
      if (!mounted) return;
      _go(() => _step = _Step.transcript);
      app.academicDataChanged();
    } catch (error) {
      if (app.handleAuthFailure(error)) return;
      if (mounted) _go(() => _saveFailed = true);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _attach() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    PickedFile? picked;
    try {
      picked = await app.pickPdf();
    } catch (_) {
      // A picker the platform could not open is the same as a cancelled one: stay on the step.
    }
    if (picked == null || !mounted) return;
    final file = picked;
    _go(() {
      _transcript = _Transcript.reading;
      _fileName = file.name;
    });
    try {
      final result = await app.api.uploadTranscript(
        session.username,
        filename: file.name,
        bytes: file.bytes,
      );
      _courseCount = result.matched.length;
      _transcript = _Transcript.done;
      app.academicDataChanged();
    } on ApiException catch (error) {
      if (app.handleAuthFailure(error)) return;
      _failure = _sentence(
        error.message == 'Request failed' ? app.t('error') : error.message,
      );
      _transcript = _Transcript.failed;
    } catch (_) {
      _failure = app.t('offline');
      _transcript = _Transcript.failed;
    }
    if (mounted) _go(() => _step = _Step.ready);
  }

  static String _sentence(String text) {
    final trimmed = text.trim();
    return trimmed.isEmpty || RegExp(r'[.!?…]$').hasMatch(trimmed)
        ? trimmed
        : '$trimmed.';
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final locale = app.locale;
    final colors = context.colors;
    final margin = pageMargin(context);
    final indent = MediaQuery.sizeOf(context).width >= AdvisuLayout.breakpointSm
        ? _gutter
        : 0.0;

    final programs = <String, String>{};
    for (final row in _rows ?? const <Curriculum>[]) {
      programs.putIfAbsent(
        row.program,
        () => programDisplayName(locale, row.program, row.programName),
      );
    }
    final programList = programs.entries.toList()
      ..sort((a, b) => _collate(a.value).compareTo(_collate(b.value)));
    final terms =
        (_rows ?? const <Curriculum>[])
            .where((row) => row.program == _program)
            .toList()
          ..sort((a, b) => b.term.compareTo(a.term));
    final name = greetingName(locale, app.session?.username);
    final programLabel = _program == _unlisted
        ? app.t('onboardingProgramUnlisted')
        : programs[_program] ?? _program ?? '';
    final bold = AdvisuType.body.copyWith(
      color: colors.foreground,
      fontWeight: FontWeight.w600,
    );
    final muted = AdvisuType.bodySm.copyWith(color: colors.foregroundMuted);

    Widget choices(List<Widget> options, {required Key key, int columns = 2}) =>
        _ChoiceGrid(
          key: key,
          indent: indent,
          columns: columns,
          children: options,
        );

    final items = <Widget>[
      // 1 · program
      _AssistantTurn(
        key: const ValueKey('ask-program'),
        pending: _rows == null && !_loadFailed,
        children: [
          Text(
            app.t('onboardingIntro', {'suffix': name.isEmpty ? '' : ', $name'}),
          ),
          Text(app.t('onboardingAskProgram'), style: bold),
        ],
      ),
      if (_loadFailed)
        _AssistantTurn(
          key: const ValueKey('load-failed'),
          children: [Text(app.t('onboardingLoadFailed'))],
        ),
      if (_rows != null && _step == _Step.program)
        choices(key: const ValueKey('program-options'), [
          for (final entry in programList)
            _Option(
              key: Key('program-${entry.key}'),
              badge: entry.key,
              label: entry.value,
              stacked: true,
              onTap: () => _go(() {
                _program = entry.key;
                _step = _Step.term;
              }),
            ),
          _Option(
            key: const Key('program-unlisted'),
            badge: '?',
            mutedBadge: true,
            label: app.t('onboardingProgramUnlisted'),
            stacked: true,
            onTap: () => _go(() {
              _program = _unlisted;
              _step = _Step.ready;
            }),
          ),
        ]),
      if (_program != null)
        _UserTurn(key: const ValueKey('picked-program'), text: programLabel),
      if (_program == _unlisted)
        _AssistantTurn(
          key: const ValueKey('unlisted'),
          children: [Text(app.t('onboardingUnlistedReply'))],
        ),

      // 2 · entry term
      if (_program != null && _program != _unlisted)
        _AssistantTurn(
          key: const ValueKey('ask-term'),
          children: [
            Text(app.t('onboardingAskTerm'), style: bold),
            Text(app.t('onboardingTermHint'), style: muted),
          ],
        ),
      if (_term != null)
        _UserTurn(
          key: ValueKey('picked-term-${_term!.term}'),
          text: termDisplayLabel(locale, _term!.label),
        ),
      if (_saving)
        _AssistantTurn(
          key: const ValueKey('saving'),
          pending: true,
          children: [
            Text(
              app.t('onboardingSaving'),
              style: AdvisuType.body.copyWith(color: colors.foregroundMuted),
            ),
          ],
        ),
      if (_saveFailed)
        _AssistantTurn(
          key: const ValueKey('save-failed'),
          children: [Text(app.t('onboardingSaveFailed'))],
        ),
      if (_step == _Step.term && !_saving)
        choices(key: ValueKey('term-options-$_saveFailed'), [
          for (final row in terms)
            _Option(
              key: Key('term-${row.term}'),
              label: termDisplayLabel(locale, row.label),
              centered: true,
              tabular: true,
              onTap: () => _chooseTerm(row),
            ),
        ]),

      // 3 · transcript
      if (_term != null && !_saving && !_saveFailed)
        _AssistantTurn(
          key: const ValueKey('ask-transcript'),
          children: [
            Text(app.t('onboardingSaved')),
            Text(app.t('onboardingAskTranscript'), style: bold),
          ],
        ),
      if (_step == _Step.transcript && _transcript == _Transcript.idle)
        choices(key: const ValueKey('transcript-options'), [
          _Option(
            key: const Key('onboarding-attach'),
            icon: AdvisuIcons.paperclip,
            label: app.t('onboardingAttach'),
            hint: app.t('onboardingAttachHint'),
            emphasis: true,
            stacked: true,
            onTap: _attach,
          ),
          _Option(
            key: const Key('onboarding-skip'),
            label: app.t('onboardingSkip'),
            centered: true,
            mutedLabel: true,
            onTap: () => _go(() {
              _transcript = _Transcript.skipped;
              _step = _Step.ready;
            }),
          ),
        ]),
      if (_transcript == _Transcript.skipped)
        _UserTurn(
          key: const ValueKey('skipped'),
          text: app.t('onboardingSkip'),
        ),
      if (_transcript
          case _Transcript.reading || _Transcript.done || _Transcript.failed)
        _UserTurn(
          key: const ValueKey('attached'),
          icon: AdvisuIcons.paperclip,
          text: app.t('onboardingAttached', {'filename': _fileName}),
        ),
      if (_transcript == _Transcript.reading)
        _AssistantTurn(
          key: const ValueKey('reading'),
          pending: true,
          children: [
            Text(
              app.t('onboardingReading'),
              style: AdvisuType.body.copyWith(color: colors.foregroundMuted),
            ),
          ],
        ),
      if (_transcript == _Transcript.done)
        _AssistantTurn(
          key: const ValueKey('transcript-done'),
          children: [
            Text(app.t('onboardingTranscriptDone', {'count': _courseCount})),
          ],
        ),
      if (_transcript == _Transcript.failed)
        _AssistantTurn(
          key: const ValueKey('transcript-failed'),
          children: [
            Text(app.t('onboardingTranscriptFailed', {'message': _failure})),
          ],
        ),

      // Ready: three starters that send when tapped.
      if (_step == _Step.ready) ...[
        _AssistantTurn(
          key: const ValueKey('ready'),
          children: [Text(app.t('onboardingReady'), style: bold)],
        ),
        choices(key: const ValueKey('starters'), columns: 1, [
          for (var i = 0; i < 3; i++)
            _Option(
              key: Key('onboarding-starter-$i'),
              icon: _starterIcons[i],
              label: app.t('starter${i + 1}'),
              arrow: true,
              onTap: widget.disabled
                  ? null
                  : () => widget.onSend(app.t('starter${i + 1}')),
            ),
        ]),
      ],
    ];

    return Semantics(
      container: true,
      explicitChildNodes: true,
      label: app.t('onboardingLabel'),
      child: SingleChildScrollView(
        controller: _scroll,
        padding: EdgeInsets.fromLTRB(
          margin,
          AdvisuSpace.s4,
          margin,
          AdvisuSpace.s6,
        ),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(
              maxWidth: AdvisuLayout.containerProse,
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _Progress(
                  done: _step == _Step.ready,
                  index: _step == _Step.ready ? _questionCount : _step.index,
                  onDismiss: widget.onDismiss,
                ),
                const SizedBox(height: AdvisuSpace.s5),
                for (final item in items)
                  Padding(
                    key: item.key,
                    padding: const EdgeInsets.only(bottom: AdvisuSpace.s4),
                    child: _RiseIn(child: item),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Folds Turkish letters onto their base letter so program names sort as a Turkish reader
/// expects (Ü next to U, not after Z).
String _collate(String text) {
  const fold = {
    'ç': 'c',
    'ğ': 'g',
    'ı': 'i',
    'İ': 'i',
    'ö': 'o',
    'ş': 's',
    'ü': 'u',
  };
  final lower = text.toLowerCase();
  final out = StringBuffer();
  for (final rune in lower.runes) {
    final char = String.fromCharCode(rune);
    out.write(fold[char] ?? char);
  }
  return out.toString();
}

/// Three quiet segments, "Step n of 3", and a way out.
class _Progress extends StatelessWidget {
  const _Progress({
    required this.done,
    required this.index,
    required this.onDismiss,
  });
  final bool done;
  final int index;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final duration = Motion.of(context).slow;
    final segments = ExcludeSemantics(
      child: Row(
        children: [
          for (var i = 0; i < _questionCount; i++) ...[
            if (i > 0) const SizedBox(width: 6),
            Expanded(
              child: AnimatedContainer(
                key: Key('onboarding-segment-$i'),
                duration: duration,
                curve: AdvisuMotion.standard,
                height: 6,
                decoration: BoxDecoration(
                  color: i < index
                      ? c.secondary
                      : (i == index ? c.primary : c.surfaceSunken),
                  borderRadius: BorderRadius.circular(AdvisuRadius.full),
                ),
              ),
            ),
          ],
        ],
      ),
    );
    final status = Semantics(
      liveRegion: true,
      child: done
          ? AdvisuIcon(
              AdvisuIcons.check,
              size: AdvisuIconMetrics.sizeSm,
              color: c.secondaryEmphasis,
              strokeWidth: 2.5,
              semanticLabel: app.t('complete'),
            )
          : Text(
              app.t('onboardingProgress', {
                'step': index + 1,
                'total': _questionCount,
              }),
              key: const Key('onboarding-progress'),
              style: AdvisuType.caption.copyWith(
                fontFamily: AdvisuType.data.fontFamily,
                fontFamilyFallback: AdvisuType.data.fontFamilyFallback,
                color: c.foregroundMuted,
              ),
            ),
    );
    // Label row above full-width segments; at large text sizes the labels wrap, never overflow.
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 48),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Flexible(child: status),
              if (!done) ...[
                const SizedBox(width: AdvisuSpace.s2),
                Flexible(
                  child: TextButton(
                    key: const Key('onboarding-later'),
                    onPressed: onDismiss,
                    style: TextButton.styleFrom(
                      foregroundColor: c.foregroundMuted,
                      padding: const EdgeInsets.symmetric(
                        horizontal: AdvisuSpace.s3,
                      ),
                    ),
                    child: Text(
                      app.t('onboardingLater'),
                      textAlign: TextAlign.end,
                      style: AdvisuType.label.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: AdvisuSpace.s1),
        segments,
      ],
    );
  }
}

/// New turns rise 12 px and fade in (`slow`, decelerate). Under reduced motion nothing moves and
/// the fade drops to `fast`.
class _RiseIn extends StatelessWidget {
  const _RiseIn({required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final motion = Motion.of(context);
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: motion.fade(AdvisuMotion.slow),
      curve: AdvisuMotion.decelerate,
      child: child,
      builder: (context, t, child) => Opacity(
        opacity: t,
        alwaysIncludeSemantics: true,
        child: motion.reduced
            ? child
            : Transform.translate(
                offset: Offset(0, 12 * (1 - t)),
                child: child,
              ),
      ),
    );
  }
}

class _AssistantTurn extends StatelessWidget {
  const _AssistantTurn({
    super.key,
    required this.children,
    this.pending = false,
  });
  final List<Widget> children;
  final bool pending;

  @override
  Widget build(BuildContext context) {
    final advisu = context.advisu;
    final c = advisu.colors;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 36,
          height: 36,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: c.surface,
            borderRadius: BorderRadius.circular(AdvisuRadius.control),
            border: Border.all(color: c.border),
            boxShadow: advisu.shadows.xs,
          ),
          child: BrandMark(size: 24, thinking: pending),
        ),
        const SizedBox(width: AdvisuSpace.s3),
        Expanded(
          child: Semantics(
            liveRegion: true,
            container: true,
            child: Container(
              padding: const EdgeInsets.symmetric(
                horizontal: AdvisuSpace.s4,
                vertical: AdvisuSpace.s3,
              ),
              decoration: BoxDecoration(
                color: c.surface,
                border: Border.all(color: c.border),
                borderRadius: const BorderRadiusDirectional.only(
                  topStart: Radius.circular(AdvisuRadius.xs),
                  topEnd: Radius.circular(AdvisuRadius.card),
                  bottomStart: Radius.circular(AdvisuRadius.card),
                  bottomEnd: Radius.circular(AdvisuRadius.card),
                ),
                boxShadow: advisu.shadows.xs,
              ),
              child: DefaultTextStyle.merge(
                style: AdvisuType.body.copyWith(color: c.foreground),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    for (var i = 0; i < children.length; i++) ...[
                      if (i > 0) const SizedBox(height: AdvisuSpace.s1 + 2),
                      children[i],
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _UserTurn extends StatelessWidget {
  const _UserTurn({super.key, required this.text, this.icon});
  final String text;
  final AdvisuIconData? icon;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return Align(
      alignment: AlignmentDirectional.centerEnd,
      child: FractionallySizedBox(
        widthFactor: 0.86,
        alignment: AlignmentDirectional.centerEnd,
        child: Align(
          alignment: AlignmentDirectional.centerEnd,
          child: Container(
            padding: const EdgeInsets.symmetric(
              horizontal: AdvisuSpace.s4,
              vertical: AdvisuSpace.s3,
            ),
            decoration: BoxDecoration(
              color: c.primary,
              borderRadius: const BorderRadiusDirectional.only(
                topStart: Radius.circular(AdvisuRadius.card),
                topEnd: Radius.circular(AdvisuRadius.card),
                bottomStart: Radius.circular(AdvisuRadius.card),
                bottomEnd: Radius.circular(AdvisuRadius.xs),
              ),
              boxShadow: context.advisu.shadows.sm,
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (icon != null) ...[
                  AdvisuIcon(
                    icon!,
                    size: AdvisuIconMetrics.sizeSm,
                    color: c.onPrimary,
                  ),
                  const SizedBox(width: AdvisuSpace.s2),
                ],
                Flexible(
                  child: Text(
                    text,
                    style: AdvisuType.body.copyWith(color: c.onPrimary),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Answer options in an even grid. In two columns an odd last option spans the full row
/// instead of sitting alone (no orphan); options in a row share the tallest height.
class _ChoiceGrid extends StatelessWidget {
  const _ChoiceGrid({
    super.key,
    required this.children,
    required this.indent,
    this.columns = 2,
  });
  final List<Widget> children;
  final double indent;
  final int columns;

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    for (var start = 0; start < children.length; start += columns) {
      final slice = children.sublist(
        start,
        math.min(start + columns, children.length),
      );
      rows.add(
        slice.length == 1
            ? slice.single
            : IntrinsicHeight(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (var i = 0; i < slice.length; i++) ...[
                      if (i > 0) const SizedBox(width: AdvisuSpace.s2),
                      Expanded(child: slice[i]),
                    ],
                  ],
                ),
              ),
      );
    }
    return Padding(
      padding: EdgeInsetsDirectional.only(start: indent),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (var i = 0; i < rows.length; i++) ...[
            if (i > 0) const SizedBox(height: AdvisuSpace.s2),
            rows[i],
          ],
        ],
      ),
    );
  }
}

/// One tappable answer: at least 48 dp tall, a hairline card that tints when emphasised.
/// [stacked] puts the badge or icon above the label so long names wrap in a narrow column.
class _Option extends StatelessWidget {
  const _Option({
    super.key,
    required this.label,
    required this.onTap,
    this.badge,
    this.icon,
    this.hint,
    this.stacked = false,
    this.centered = false,
    this.emphasis = false,
    this.mutedBadge = false,
    this.mutedLabel = false,
    this.tabular = false,
    this.arrow = false,
  });
  final String label;
  final VoidCallback? onTap;
  final String? badge;
  final AdvisuIconData? icon;
  final String? hint;
  final bool stacked;
  final bool centered;
  final bool emphasis;
  final bool mutedBadge;
  final bool mutedLabel;
  final bool tabular;
  final bool arrow;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget? leading;
    if (badge != null) {
      leading = Container(
        constraints: const BoxConstraints(minWidth: 36),
        height: 28,
        padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s1 + 2),
        decoration: BoxDecoration(
          color: mutedBadge ? c.surfaceSunken : c.primarySubtle,
          borderRadius: BorderRadius.circular(AdvisuRadius.sm),
        ),
        // Sized to the code, not the column (a Container with `alignment` would fill it).
        child: Center(
          widthFactor: 1,
          child: Text(
            badge!,
            style: AdvisuType.data.copyWith(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: mutedBadge ? c.foregroundMuted : c.primaryEmphasis,
            ),
          ),
        ),
      );
    } else if (icon != null) {
      leading = emphasis
          ? Container(
              width: 32,
              height: 32,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: c.primary,
                borderRadius: BorderRadius.circular(AdvisuRadius.sm),
              ),
              child: AdvisuIcon(
                icon!,
                size: AdvisuIconMetrics.sizeSm,
                color: c.onPrimary,
              ),
            )
          : IconTile(icon!, size: 36);
    }

    final title = Text(
      label,
      textAlign: centered ? TextAlign.center : TextAlign.start,
      style: AdvisuType.bodySm.copyWith(
        color: mutedLabel ? c.foregroundMuted : c.foreground,
        fontWeight: emphasis || tabular ? FontWeight.w600 : FontWeight.w500,
        fontFeatures: tabular ? const [FontFeature.tabularFigures()] : null,
      ),
    );
    final texts = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: centered
          ? CrossAxisAlignment.center
          : CrossAxisAlignment.start,
      children: [
        title,
        if (hint != null) ...[
          const SizedBox(height: 2),
          Text(
            hint!,
            style: AdvisuType.caption.copyWith(color: c.foregroundMuted),
          ),
        ],
      ],
    );

    final Widget content;
    if (leading == null) {
      content = Align(
        alignment: centered
            ? Alignment.center
            : AlignmentDirectional.centerStart,
        child: texts,
      );
    } else if (stacked) {
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisAlignment: MainAxisAlignment.start,
        children: [
          leading,
          const SizedBox(height: AdvisuSpace.s2),
          texts,
        ],
      );
    } else {
      content = Row(
        children: [
          leading,
          const SizedBox(width: AdvisuSpace.s3),
          Expanded(child: texts),
          if (arrow) ...[
            const SizedBox(width: AdvisuSpace.s2),
            AdvisuIcon(
              AdvisuIcons.arrowUpRight,
              size: AdvisuIconMetrics.sizeSm,
              color: c.foregroundMuted,
            ),
          ],
        ],
      );
    }

    return MergeSemantics(
      child: Semantics(
        button: true,
        enabled: onTap != null,
        child: Material(
          color: emphasis ? c.primarySubtle : c.surface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(AdvisuRadius.control),
            side: BorderSide(
              color: emphasis ? c.primary.withValues(alpha: 0.4) : c.border,
            ),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 52),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: AdvisuSpace.s3,
                  vertical: AdvisuSpace.s3,
                ),
                child: content,
              ),
            ),
          ),
        ),
      ),
    );
  }
}
