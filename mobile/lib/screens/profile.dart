import 'package:flutter/material.dart';

import '../api.dart';
import '../state.dart';
import '../widgets/logo.dart';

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

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_loaded) {
      _loaded = true;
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
    final match = _curricula.where(
      (row) => row.program == _program && row.term == _term,
    );
    if (session == null || match.isEmpty) return;
    setState(() => _saving = true);
    try {
      await app.api.saveProfile(
        session.username,
        curriculum: match.first,
        academicYear: _year,
      );
      final audit = await app.api.degreeAudit(session.username);
      if (mounted) {
        setState(() => _audit = audit);
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(app.t('saved'))));
      }
    } catch (error) {
      if (!app.handleAuthFailure(error) && mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(app.t('error'))));
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final theme = Theme.of(context);
    final programs = {for (final row in _curricula) row.program}.toList()
      ..sort();
    final terms = _curricula.where((row) => row.program == _program).toList();
    return Scaffold(
      appBar: AppBar(title: Text(app.t('profileTitle'))),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
              children: [
                _auditCard(app, theme),
                const SizedBox(height: 16),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Eyebrow(app.t('program')),
                        const SizedBox(height: 8),
                        DropdownButtonFormField<String>(
                          key: const Key('program'),
                          initialValue: programs.contains(_program)
                              ? _program
                              : null,
                          items: [
                            for (final program in programs)
                              DropdownMenuItem(
                                value: program,
                                child: Text(program),
                              ),
                          ],
                          onChanged: (value) => setState(() {
                            _program = value;
                            _term = null;
                          }),
                        ),
                        const SizedBox(height: 16),
                        Eyebrow(app.t('term')),
                        const SizedBox(height: 8),
                        DropdownButtonFormField<String>(
                          key: ValueKey('term-$_program'),
                          initialValue: terms.any((row) => row.term == _term)
                              ? _term
                              : null,
                          isExpanded: true,
                          items: [
                            for (final row in terms)
                              DropdownMenuItem(
                                value: row.term,
                                child: Text(
                                  row.label,
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                          ],
                          onChanged: (value) => setState(() => _term = value),
                        ),
                        const SizedBox(height: 16),
                        Eyebrow(app.t('year')),
                        const SizedBox(height: 8),
                        DropdownButtonFormField<int?>(
                          initialValue: _year,
                          items: [
                            DropdownMenuItem<int?>(
                              value: null,
                              child: Text(app.t('yearUnset')),
                            ),
                            for (final year in [1, 2, 3, 4])
                              DropdownMenuItem<int?>(
                                value: year,
                                child: Text('$year'),
                              ),
                          ],
                          onChanged: (value) => setState(() => _year = value),
                        ),
                        const SizedBox(height: 20),
                        FilledButton(
                          key: const Key('save-profile'),
                          onPressed:
                              _saving || _program == null || _term == null
                              ? null
                              : _save,
                          child: Text(app.t('save')),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                _settingsCard(app, theme),
              ],
            ),
    );
  }

  Widget _auditCard(AppState app, ThemeData theme) {
    final audit = _audit;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(child: Eyebrow(app.t('audit'))),
                if (audit != null && audit.available)
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: theme.colorScheme.tertiary.withValues(alpha: 0.16),
                      borderRadius: BorderRadius.circular(20),
                    ),
                    child: Text(
                      app.t(
                        audit.status == 'complete' ? 'complete' : 'inProgress',
                      ),
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: theme.colorScheme.onSurface,
                      ),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 10),
            if (audit == null || !audit.available)
              Text(
                audit?.message ?? app.t('auditNeedProfile'),
                style: TextStyle(
                  color: theme.colorScheme.onSurfaceVariant,
                  height: 1.4,
                ),
              )
            else ...[
              Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(
                    '${audit.completedSu ?? 0}',
                    key: const Key('audit-completed'),
                    style: theme.textTheme.headlineMedium?.copyWith(
                      fontSize: 44,
                      height: 1,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Flexible(
                    child: Padding(
                      padding: const EdgeInsets.only(bottom: 5),
                      child: Text(
                        app.t('suOf', {'total': '${audit.totalSu}'}),
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              BrandProgress(value: audit.fraction, height: 10),
              const SizedBox(height: 16),
              for (final category in audit.categories)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: Column(
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              _title(category.name),
                              style: const TextStyle(
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ),
                          Text(
                            '${category.completed}/${category.required ?? '—'}',
                            style: theme.textTheme.labelLarge?.copyWith(
                              fontFeatures: const [
                                FontFeature.tabularFigures(),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      BrandProgress(
                        value:
                            (category.required == null ||
                                category.required == 0)
                            ? 0
                            : category.completed / category.required!,
                        height: 5,
                      ),
                    ],
                  ),
                ),
              if (audit.missingRequired.isNotEmpty)
                Text.rich(
                  TextSpan(
                    children: [
                      TextSpan(
                        text: '${app.t('missingRequired')}: ',
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                      TextSpan(text: audit.missingRequired.join(', ')),
                    ],
                  ),
                ),
              const SizedBox(height: 8),
              Text(
                app.t('deterministic'),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  String _title(String raw) => raw
      .split(' ')
      .map(
        (word) => word.isEmpty
            ? word
            : '${word[0].toUpperCase()}${word.substring(1)}',
      )
      .join(' ');

  Widget _settingsCard(AppState app, ThemeData theme) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Eyebrow(app.t('settings')),
            const SizedBox(height: 12),
            Text(
              app.t('theme'),
              style: const TextStyle(fontWeight: FontWeight.w500),
            ),
            const SizedBox(height: 8),
            SegmentedButton<ThemeMode>(
              showSelectedIcon: false,
              segments: [
                ButtonSegment(
                  value: ThemeMode.system,
                  label: Text(app.t('themeSystem')),
                ),
                ButtonSegment(
                  value: ThemeMode.light,
                  label: Text(app.t('themeLight')),
                ),
                ButtonSegment(
                  value: ThemeMode.dark,
                  label: Text(app.t('themeDark')),
                ),
              ],
              selected: {app.themeMode},
              onSelectionChanged: (value) => app.setThemeMode(value.first),
            ),
            const SizedBox(height: 16),
            Text(
              app.t('language'),
              style: const TextStyle(fontWeight: FontWeight.w500),
            ),
            const SizedBox(height: 8),
            SegmentedButton<String>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: 'tr', label: Text('Türkçe')),
                ButtonSegment(value: 'en', label: Text('English')),
              ],
              selected: {app.locale},
              onSelectionChanged: (value) => app.setLocale(value.first),
            ),
            const SizedBox(height: 16),
            OutlinedButton.icon(
              key: const Key('sign-out'),
              onPressed: app.signOut,
              icon: const Icon(Icons.logout_rounded, size: 18),
              label: Text(
                '${app.t('signOut')} · ${app.session?.username ?? ''}',
              ),
            ),
            const SizedBox(height: 12),
            Center(
              child: Text(
                app.t('footer'),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
