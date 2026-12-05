import 'package:flutter/material.dart';

import '../design/icons.dart';
import '../design/theme.dart';
import '../state.dart';
import 'chat.dart';
import 'courses.dart';
import 'profile.dart';
import 'schedule.dart';

/// Four destinations in a bottom bar — the same four as the web shell, in the same order, with
/// the same icons (ported from the web icon set).
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    NavigationDestination destination(AdvisuIconData icon, String label) => NavigationDestination(
      icon: AdvisuIcon(icon),
      selectedIcon: AdvisuIcon(icon, strokeWidth: 2.1),
      label: label,
      tooltip: '',
    );
    return Scaffold(
      body: IndexedStack(
        index: _index,
        children: const [ChatScreen(), ScheduleScreen(), CoursesScreen(), ProfileScreen()],
      ),
      bottomNavigationBar: DecoratedBox(
        decoration: BoxDecoration(border: Border(top: BorderSide(color: context.colors.shellBorder))),
        child: NavigationBar(
          selectedIndex: _index,
          onDestinationSelected: (index) => setState(() => _index = index),
          destinations: [
            destination(AdvisuIcons.chat, app.t('navChat')),
            destination(AdvisuIcons.calendar, app.t('navSchedule')),
            destination(AdvisuIcons.book, app.t('navCourses')),
            destination(AdvisuIcons.cap, app.t('navProfile')),
          ],
        ),
      ),
    );
  }
}
