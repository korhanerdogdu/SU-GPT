import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';
import '../widgets/ui.dart';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  List<Curriculum> _curricula = [];
  String? _program;
  String? _term;
  int? _year;
  DegreeAudit? _audit;
  bool _loading = true;
  bool _saving = false;
  bool _loaded = false;
  int _revision = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final revision = AppScope.of(context).academicDataRevision;
    if (!_loaded || revision != _revision) {
      _loaded = true;
      _revision = revision;
      _load();
    }
  }

  Future<void> _load() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    try {
      final curricula = await app.api.curricula();
      final profile = await app.api.profile(session.username);
      DegreeAudit? audit;
      if (profile.isComplete) {
        audit = await app.api.degreeAudit(session.username);
      }
      if (mounted) {
        setState(() {
          _curricula = curricula;
          _program = profile.major;
          _term = profile.curriculumTerm;
          _year = profile.academicYear;
          _audit = audit;
        });
      }
    } catch (error) {
      app.handleAuthFailure(error);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _save() async {
    final app = AppScope.of(context);
    final session = app.session;
    final match = _curricula.where((row) => row.program == _program && row.term == _term);
    if (session == null || match.isEmpty) return;
    setState(() => _saving = true);
    try {
      await app.api.saveProfile(session.username, curriculum: match.first, academicYear: _year);
      final audit = await app.api.degreeAudit(session.username);
      if (mounted) {
        setState(() => _audit = audit);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(app.t('saved'))));
      }
    } catch (error) {
      if (!app.handleAuthFailure(error) && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(app.t('error'))));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : PageBody(
                children: [
                  PageIntro(eyebrow: app.t('profileEyebrow'), title: app.t('profileTitle'), lede: app.t('profileLede')),
                  _AuditCard(app: app, audit: _audit),
                  const SizedBox(height: AdvisuSpace.s4),
                  _curriculumCard(app),
                  const SizedBox(height: AdvisuSpace.s4),
                  _SettingsCard(app: app),
                ],
              ),
      ),
    );
  }

  Widget _curriculumCard(AppState app) {
    final programs = {for (final row in _curricula) row.program}.toList()..sort();
    final terms = _curricula.where((row) => row.program == _program).toList();
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Eyebrow(app.t('curriculum')),
          const SizedBox(height: AdvisuSpace.s4),
          _Field(
            label: app.t('program'),
            child: DropdownButtonFormField<String>(
              key: const Key('program'),
              initialValue: programs.contains(_program) ? _program : null,
              isExpanded: true,
              style: AdvisuType.body.copyWith(color: context.colors.foreground),
              icon: const AdvisuIcon(AdvisuIcons.chevronDown, size: AdvisuIconMetrics.sizeMd),
              items: [for (final program in programs) DropdownMenuItem(value: program, child: Text(program))],
              onChanged: (value) => setState(() {
                _program = value;
                _term = null;
              }),
            ),
          ),
          _Field(
            label: app.t('term'),
            child: DropdownButtonFormField<String>(
              key: ValueKey('term-$_program'),
              initialValue: terms.any((row) => row.term == _term) ? _term : null,
              isExpanded: true,
              style: AdvisuType.body.copyWith(color: context.colors.foreground),
              icon: const AdvisuIcon(AdvisuIcons.chevronDown, size: AdvisuIconMetrics.sizeMd),
              items: [
                for (final row in terms)
                  DropdownMenuItem(value: row.term, child: Text(row.label, overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (value) => setState(() => _term = value),
            ),
          ),
          _Field(
            label: app.t('year'),
            child: DropdownButtonFormField<int?>(
              initialValue: _year,
              isExpanded: true,
              style: AdvisuType.body.copyWith(color: context.colors.foreground),
              icon: const AdvisuIcon(AdvisuIcons.chevronDown, size: AdvisuIconMetrics.sizeMd),
              items: [
                DropdownMenuItem<int?>(value: null, child: Text(app.t('yearUnset'))),
                for (final year in [1, 2, 3, 4]) DropdownMenuItem<int?>(value: year, child: Text('$year')),
              ],
              onChanged: (value) => setState(() => _year = value),
            ),
          ),
          const SizedBox(height: AdvisuSpace.s2),
          FilledButton(
            key: const Key('save-profile'),
            onPressed: _saving || _program == null || _term == null ? null : _save,
            child: _saving ? const ButtonSpinner() : Text(app.t('save')),
          ),
        ],
      ),
    );
  }
}

class _Field extends StatelessWidget {
  const _Field({required this.label, required this.child});
  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: AdvisuSpace.s4),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(label, style: AdvisuType.label.copyWith(color: context.colors.foreground, fontWeight: FontWeight.w600)),
        const SizedBox(height: AdvisuSpace.s2),
        child,
      ],
    ),
  );
}

/// The server-computed audit. Numbers are displayed exactly as returned; only the bar fractions
/// are derived for display.
class _AuditCard extends StatelessWidget {
  const _AuditCard({required this.app, required this.audit});
  final AppState app;
  final DegreeAudit? audit;

  String _title(String raw) =>
      raw.split(' ').map((word) => word.isEmpty ? word : '${word[0].toUpperCase()}${word.substring(1)}').join(' ');

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final audit = this.audit;
    final available = audit != null && audit.available;
    return SurfaceCard(
      elevated: available,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(child: Eyebrow(app.t('audit'), color: c.primaryEmphasis)),
              if (available)
                StatusChip(
                  label: app.t(audit.status == 'complete' ? 'complete' : 'inProgress'),
                  tone: audit.status == 'complete' ? Tone.success : Tone.accent,
                  icon: audit.status == 'complete' ? AdvisuIcons.check : AdvisuIcons.clock,
                ),
            ],
          ),
          const SizedBox(height: AdvisuSpace.s4),
          if (!available)
            InlineNotice(audit?.message ?? app.t('auditNeedProfile'), tone: Tone.primary)
          else ...[
            Wrap(
              crossAxisAlignment: WrapCrossAlignment.end,
              spacing: AdvisuSpace.s2,
              children: [
                Text(
                  '${audit.completedSu ?? 0}',
                  key: const Key('audit-completed'),
                  style: AdvisuType.numeralXl.copyWith(color: c.foreground),
                ),
                Padding(
                  padding: const EdgeInsets.only(bottom: AdvisuSpace.s2),
                  child: Text(
                    app.t('suOf', {'total': '${audit.totalSu}'}),
                    style: AdvisuType.body.copyWith(color: c.foregroundMuted),
                  ),
                ),
              ],
            ),
            const SizedBox(height: AdvisuSpace.s4),
            BrandProgress(
              value: audit.fraction,
              height: 10,
              complete: audit.status == 'complete',
              semanticLabel: app.t('auditProgress'),
            ),
            if (audit.categories.isNotEmpty) ...[
              const SizedBox(height: AdvisuSpace.s6),
              Eyebrow(app.t('categories')),
              const SizedBox(height: AdvisuSpace.s3),
              for (final category in audit.categories) _CategoryRow(title: _title(category.name), category: category),
            ],
            if (audit.missingRequired.isNotEmpty) ...[
              const SizedBox(height: AdvisuSpace.s2),
              Text(
                app.t('missingRequired'),
                style: AdvisuType.label.copyWith(color: c.foreground, fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: AdvisuSpace.s2),
              Wrap(
                spacing: AdvisuSpace.s2,
                runSpacing: AdvisuSpace.s2,
                children: [
                  for (final code in audit.missingRequired) StatusChip(label: code, tone: Tone.accent),
                ],
              ),
            ],
            const SizedBox(height: AdvisuSpace.s5),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                AdvisuIcon(AdvisuIcons.shieldCheck, size: AdvisuIconMetrics.sizeSm, color: c.secondaryEmphasis),
                const SizedBox(width: AdvisuSpace.s2),
                Expanded(
                  child: Text(app.t('deterministic'), style: AdvisuType.caption.copyWith(color: c.foregroundMuted)),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class _CategoryRow extends StatelessWidget {
  const _CategoryRow({required this.title, required this.category});
  final String title;
  final AuditCategory category;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final required = category.required;
    final fraction = (required == null || required == 0) ? 0.0 : (category.completed / required).toDouble();
    return Padding(
      padding: const EdgeInsets.only(bottom: AdvisuSpace.s4),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Expanded(child: Text(title, style: AdvisuType.bodySm.copyWith(color: c.foreground, fontWeight: FontWeight.w500))),
              const SizedBox(width: AdvisuSpace.s2),
              Text('${category.completed}/${required ?? '—'}', style: AdvisuType.data.copyWith(color: c.foreground)),
            ],
          ),
          const SizedBox(height: AdvisuSpace.s2),
          BrandProgress(value: fraction, height: 6, complete: fraction >= 1, semanticLabel: title),
        ],
      ),
    );
  }
}

class _SettingsCard extends StatelessWidget {
  const _SettingsCard({required this.app});
  final AppState app;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    Widget label(String text) => Padding(
      padding: const EdgeInsets.only(bottom: AdvisuSpace.s2),
      child: Text(text, style: AdvisuType.label.copyWith(color: c.foreground, fontWeight: FontWeight.w600)),
    );
    return SurfaceCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Eyebrow(app.t('settings')),
          const SizedBox(height: AdvisuSpace.s4),
          label(app.t('theme')),
          SegmentedButton<ThemeMode>(
            showSelectedIcon: false,
            segments: [
              ButtonSegment(value: ThemeMode.system, label: Text(app.t('themeSystem'))),
              ButtonSegment(
                value: ThemeMode.light,
                icon: const AdvisuIcon(AdvisuIcons.sun, size: AdvisuIconMetrics.sizeSm),
                label: Text(app.t('themeLight')),
              ),
              ButtonSegment(
                value: ThemeMode.dark,
                icon: const AdvisuIcon(AdvisuIcons.moon, size: AdvisuIconMetrics.sizeSm),
                label: Text(app.t('themeDark')),
              ),
            ],
            selected: {app.themeMode},
            onSelectionChanged: (value) => app.setThemeMode(value.first),
          ),
          const SizedBox(height: AdvisuSpace.s5),
          label(app.t('language')),
          SegmentedButton<String>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: 'tr', label: Text('Türkçe')),
              ButtonSegment(value: 'en', label: Text('English')),
            ],
            selected: {app.locale},
            onSelectionChanged: (value) => app.setLocale(value.first),
          ),
          const SizedBox(height: AdvisuSpace.s2),
          Text(app.t('answerLanguage'), style: AdvisuType.caption.copyWith(color: c.foregroundMuted)),
          const SizedBox(height: AdvisuSpace.s6),
          Divider(color: c.border),
          const SizedBox(height: AdvisuSpace.s4),
          Text(
            app.t('signedInAs', {'name': app.session?.username ?? ''}),
            style: AdvisuType.bodySm.copyWith(color: c.foregroundMuted),
          ),
          const SizedBox(height: AdvisuSpace.s3),
          OutlinedButton.icon(
            key: const Key('sign-out'),
            onPressed: app.signOut,
            icon: const AdvisuIcon(AdvisuIcons.signOut, size: AdvisuIconMetrics.sizeMd),
            label: Text(app.t('signOut')),
          ),
          const SizedBox(height: AdvisuSpace.s5),
          Text(
            app.t('footer'),
            textAlign: TextAlign.center,
            style: AdvisuType.caption.copyWith(color: c.foregroundMuted),
          ),
        ],
      ),
    );
  }
}
