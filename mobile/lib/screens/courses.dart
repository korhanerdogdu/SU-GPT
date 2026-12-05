import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../state.dart';

class CoursesScreen extends StatefulWidget {
  const CoursesScreen({super.key});

  @override
  State<CoursesScreen> createState() => _CoursesScreenState();
}

class _CoursesScreenState extends State<CoursesScreen> {
  List<Course> _saved = [];
  List<Course> _results = [];
  double? _gpa;
  bool _loading = true;
  bool _loaded = false;
  Timer? _debounce;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_loaded) {
      _loaded = true;
      _load();
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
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
    if (query.trim().length < 2) {
      setState(() => _results = []);
      return;
    }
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
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(app.t('error'))));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final theme = Theme.of(context);
    final totalSu = _saved.fold<num>(
      0,
      (sum, course) => sum + course.suCredits,
    );
    final savedIds = {for (final course in _saved) course.id};
    return Scaffold(
      appBar: AppBar(title: Text(app.t('coursesTitle'))),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        app.t('coursesCount', {
                          'count': _saved.length,
                          'su': totalSu,
                        }),
                        style: theme.textTheme.titleMedium,
                      ),
                    ),
                    if (_gpa != null)
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 6,
                        ),
                        decoration: BoxDecoration(
                          color: theme.colorScheme.primary.withValues(
                            alpha: 0.12,
                          ),
                          borderRadius: BorderRadius.circular(20),
                        ),
                        child: Text(
                          app.t('gpa', {'value': _gpa!.toStringAsFixed(2)}),
                          style: TextStyle(
                            color: theme.colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                  ],
                ),
                const SizedBox(height: 12),
                TextField(
                  key: const Key('course-search'),
                  onChanged: _search,
                  decoration: InputDecoration(
                    hintText: app.t('coursesSearch'),
                    prefixIcon: const Icon(Icons.search_rounded),
                  ),
                ),
                for (final course in _results)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      course.code,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    subtitle: Text(
                      course.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    trailing: savedIds.contains(course.id)
                        ? Text(
                            app.t('added'),
                            style: TextStyle(
                              color: theme.colorScheme.secondary,
                              fontWeight: FontWeight.w600,
                            ),
                          )
                        : OutlinedButton(
                            onPressed: () => _persist([..._saved, course]),
                            child: Text(app.t('add')),
                          ),
                  ),
                const SizedBox(height: 16),
                if (_saved.isEmpty)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Column(
                        children: [
                          Icon(
                            Icons.inbox_outlined,
                            size: 32,
                            color: theme.colorScheme.primary,
                          ),
                          const SizedBox(height: 10),
                          Text(
                            app.t('coursesEmpty'),
                            style: theme.textTheme.titleMedium,
                          ),
                          const SizedBox(height: 6),
                          Text(
                            app.t('coursesEmptyBody'),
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
                    clipBehavior: Clip.antiAlias,
                    child: Column(
                      children: [
                        for (var i = 0; i < _saved.length; i++) ...[
                          if (i > 0) const Divider(),
                          ListTile(
                            dense: true,
                            leading: Icon(
                              Icons.check_rounded,
                              color: theme.colorScheme.secondary,
                            ),
                            title: Text(
                              _saved[i].code,
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                                fontSize: 15,
                              ),
                            ),
                            subtitle: Text(
                              _saved[i].title,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                            trailing: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  '${_saved[i].suCredits} SU${_saved[i].grade == null ? '' : ' · ${_saved[i].grade}'}',
                                  style: theme.textTheme.labelMedium?.copyWith(
                                    color: theme.colorScheme.onSurfaceVariant,
                                  ),
                                ),
                                IconButton(
                                  tooltip: app.t('remove'),
                                  icon: const Icon(
                                    Icons.close_rounded,
                                    size: 18,
                                  ),
                                  onPressed: () =>
                                      _persist([..._saved]..removeAt(i)),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
              ],
            ),
    );
  }
}
