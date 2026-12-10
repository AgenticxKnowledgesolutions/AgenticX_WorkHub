// LMS programme types (owner, 2 Dec 2026: Workshop, Orientation, FDP and Webinar added next to
// Courses and Internships). Each type has its own page: /training?view=<view>.
import { BookOpen, Briefcase, Wrench, Compass, Presentation, Video } from 'lucide-react';

export const PROGRAMS = [
  { view: 'courses', type: 'COURSE', plural: 'Courses', single: 'Course', icon: BookOpen, weeks: 12 },
  { view: 'internships', type: 'INTERNSHIP', plural: 'Internships', single: 'Internship', icon: Briefcase, weeks: 12 },
  { view: 'workshops', type: 'WORKSHOP', plural: 'Workshops', single: 'Workshop', icon: Wrench, weeks: 0 },
  { view: 'orientations', type: 'ORIENTATION', plural: 'Orientations', single: 'Orientation', icon: Compass, weeks: 0 },
  { view: 'fdps', type: 'FDP', plural: 'FDPs', single: 'FDP', long: 'Faculty Development Programme (FDP)', icon: Presentation, weeks: 0 },
  { view: 'webinars', type: 'WEBINAR', plural: 'Webinars', single: 'Webinar', icon: Video, weeks: 0 },
];

export const programByView = (view, tab) =>
  PROGRAMS.find((p) => p.view === view) || (tab === 'internships' ? PROGRAMS[1] : PROGRAMS[0]);

export const programByType = (type) => PROGRAMS.find((p) => p.type === (type || 'COURSE')) || PROGRAMS[0];
