import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';
import '../widgets/ui.dart';

class CoursesScreen extends StatefulWidget {
  const CoursesScreen({super.key});

  @override
  State<CoursesScreen> createState() => _CoursesScreenState();
}

class _CoursesScreenState extends State<CoursesScreen> {
  final _query = TextEditingController();
  List<Course> _saved = [];
  List<Course> _results = [];
  double? _gpa;
  bool _loading = true;
  bool _loaded = false;
  int _revision = 0;
  Timer? _debounce;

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

  @override
  void dispose() {
    _debounce?.cancel();
    _query.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    try {
      final saved = await app.api.userCourses(session.username);
      double? gpa;
      try {
        gpa = await app.api.gpa(session.username);
      } catch (_) {
        // GPA is informational; never block the list on it.
      }
      if (mounted) {
        setState(() {
          _saved = saved;
          _gpa = gpa;
        });
      }
    } catch (error) {
      app.handleAuthFailure(error);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _search(String query) {
    _debounce?.cancel();
    final short = query.trim().length < 2;
    setState(() {
      if (short) _results = [];
    });
    if (short) return;
    _debounce = Timer(const Duration(milliseconds: 300), () async {
      final app = AppScope.of(context);
      try {
        final results = await app.api.searchCourses(query.trim());
        if (mounted) setState(() => _results = results);
      } catch (error) {
        app.handleAuthFailure(error);
      }
    });
  }

  void _clearSearch() {
    _query.clear();
    _search('');
  }

  Future<void> _persist(List<Course> next) async {
    final app = AppScope.of(context);
    final session = app.session;
    if (session == null) return;
    final previous = _saved;
    setState(() => _saved = next);
    try {
      final saved = await app.api.saveUserCourses(session.username, next);
      if (mounted) setState(() => _saved = saved);
      _load();
    } catch (error) {
      if (app.handleAuthFailure(error)) return;
      if (mounted) {
        setState(() => _saved = previous);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(app.t('error'))));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final totalSu = _saved.fold<num>(0, (sum, course) => sum + course.suCredits);
    final savedIds = {for (final course in _saved) course.id};
    return Scaffold(
      body: SafeArea(
        bottom: false,
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : PageBody(
                children: [
                  PageIntro(eyebrow: app.t('coursesEyebrow'), title: app.t('coursesTitle'), lede: app.t('coursesLede')),
                  SurfaceCard(
                    padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s5, vertical: AdvisuSpace.s4),
                    child: Row(
                      children: [
                        Expanded(child: Stat(value: '${_saved.length}', label: app.t('statCourses'))),
                        Expanded(child: Stat(value: '$totalSu', label: app.t('statCredits'))),
                        Expanded(
                          child: Stat(
                            value: _gpa == null ? '—' : _gpa!.toStringAsFixed(2),
                            label: app.t('statGpa'),
                            valueKey: const Key('gpa'),
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: AdvisuSpace.s6),
                  TextField(
                    key: const Key('course-search'),
                    controller: _query,
                    onChanged: _search,
                    textInputAction: TextInputAction.search,
                    autocorrect: false,
                    decoration: InputDecoration(
                      hintText: app.t('coursesSearch'),
                      prefixIcon: const AdvisuIcon(AdvisuIcons.search, size: AdvisuIconMetrics.sizeMd),
                      suffixIcon: _query.text.isEmpty
                          ? null
                          : IconButton(
                              tooltip: app.t('cancel'),
                              onPressed: _clearSearch,
                              icon: const AdvisuIcon(AdvisuIcons.close, size: AdvisuIconMetrics.sizeMd),
                            ),
                    ),
                  ),
                  if (_results.isNotEmpty) ...[
                    const SizedBox(height: AdvisuSpace.s4),
                    Eyebrow(app.t('searchResults')),
                    const SizedBox(height: AdvisuSpace.s2),
                    SurfaceCard(
                      padding: const EdgeInsets.symmetric(vertical: AdvisuSpace.s1),
                      child: Column(
                        children: [
                          for (var i = 0; i < _results.length; i++) ...[
                            if (i > 0) const Divider(indent: AdvisuSpace.s4, endIndent: AdvisuSpace.s4),
                            _CourseTile(
                              course: _results[i],
                              trailing: savedIds.contains(_results[i].id)
                                  ? StatusChip(label: app.t('added'), tone: Tone.success, icon: AdvisuIcons.check)
                                  : OutlinedButton.icon(
                                      onPressed: () => _persist([..._saved, _results[i]]),
                                      icon: const AdvisuIcon(AdvisuIcons.plus, size: AdvisuIconMetrics.sizeSm),
                                      label: Text(app.t('add')),
                                    ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                  const SizedBox(height: AdvisuSpace.s6),
                  if (_saved.isEmpty)
                    EmptyState(icon: AdvisuIcons.inbox, title: app.t('coursesEmpty'), body: app.t('coursesEmptyBody'))
                  else ...[
                    Eyebrow(app.t('savedCourses')),
                    const SizedBox(height: AdvisuSpace.s2),
                    SurfaceCard(
                      padding: const EdgeInsets.symmetric(vertical: AdvisuSpace.s1),
                      child: Column(
                        children: [
                          for (var i = 0; i < _saved.length; i++) ...[
                            if (i > 0) const Divider(indent: AdvisuSpace.s4, endIndent: AdvisuSpace.s4),
                            _CourseTile(
                              course: _saved[i],
                              leading: AdvisuIcon(AdvisuIcons.check, size: AdvisuIconMetrics.sizeMd, color: c.secondaryEmphasis),
                              meta: '${_saved[i].suCredits} SU${_saved[i].grade == null ? '' : ' · ${_saved[i].grade}'}',
                              trailing: IconButton(
                                tooltip: '${app.t('remove')} ${_saved[i].code}',
                                icon: const AdvisuIcon(AdvisuIcons.close, size: AdvisuIconMetrics.sizeMd),
                                onPressed: () => _persist([..._saved]..removeAt(i)),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                ],
              ),
      ),
    );
  }
}

class _CourseTile extends StatelessWidget {
  const _CourseTile({required this.course, required this.trailing, this.leading, this.meta});
  final Course course;
  final Widget trailing;
  final Widget? leading;
  final String? meta;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    return ConstrainedBox(
      constraints: const BoxConstraints(minHeight: 64),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(AdvisuSpace.s4, AdvisuSpace.s2, AdvisuSpace.s2, AdvisuSpace.s2),
        child: Row(
          children: [
            if (leading != null) ...[leading!, const SizedBox(width: AdvisuSpace.s3)],
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(course.code, style: AdvisuType.data.copyWith(color: c.foreground, fontWeight: FontWeight.w600)),
                  const SizedBox(height: 2),
                  Text(
                    course.title,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: AdvisuType.bodySm.copyWith(color: c.foregroundMuted),
                  ),
                  if (meta != null) ...[
                    const SizedBox(height: 2),
                    Text(meta!, style: AdvisuType.caption.copyWith(color: c.foregroundMuted)),
                  ],
                ],
              ),
            ),
            const SizedBox(width: AdvisuSpace.s2),
            trailing,
          ],
        ),
      ),
    );
  }
}
