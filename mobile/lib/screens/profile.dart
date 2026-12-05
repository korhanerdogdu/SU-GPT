import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../l10n.dart';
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
      if (mounted) {
        setState(() {
          _curricula = curricula;
          _program = profile.major;
          _term = profile.curriculumTerm;
          _year = profile.academicYear;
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
      if (mounted) {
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
                  PageIntro(title: app.t('profileTitle')),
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
          Kicker(app.t('curriculum')),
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
                  DropdownMenuItem(
                    value: row.term,
                    child: Text(termDisplayLabel(app.locale, row.label), overflow: TextOverflow.ellipsis),
                  ),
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

/// Account: appearance, interface language, who is signed in, and sign-out. The degree audit is
/// not here: it lives in the chat ("Mezuniyete ne kaldı?"), so nothing is duplicated.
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
          Kicker(app.t('settings')),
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
