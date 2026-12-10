"""Load AgenticX's real courses (copied from agenticx.co.in/courses on 17 Nov 2026).
18 Nov 2026: titles updated to the owner's official course list; Tally Prime, Tally Comprehensive and
SAP FICO added; internships AKS-INT-AI_ML and AKS-INT-PFS added. Other internships are added in the app.

Usage (in backend/):
    python manage.py load_website_courses               # add or update the courses below
    python manage.py load_website_courses --remove-demo # also delete the demo courses AGX-CRS-DS / AGX-CRS-GENAI
                                                        # (and their demo batches, classes and students)

Safe to run more than once: courses are matched by course code and updated, never duplicated.
Course codes are not shown on the website; they follow the owner's pattern (AKS-AI_ML, AKS-PFS).
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.training.models import Course, Batch

DEMO_CODES = ['AGX-CRS-DS', 'AGX-CRS-GENAI']

COURSES = [
    {
        'course_code': 'AKS-AI_ML',
        'title': 'Artificial Intelligence & Machine Learning',
        'duration_text': '4 Months', 'duration_weeks': 16, 'delivery_mode': 'HYBRID',
        'description': (
            'Career transformation program taking learners from foundational programming and analytics to real-world '
            'Artificial Intelligence and Machine Learning applications. Project-first: every concept is implemented '
            'through hands-on labs, industry datasets and mentor-guided projects. Learners build expertise in Python, '
            'Data Analysis, Machine Learning, Deep Learning, Generative AI, Prompt Engineering and Deployment, and '
            'graduate with a professional GitHub portfolio. 6+ industry projects.'
        ),
        'syllabus': (
            'Month 1: Python Foundations\n'
            'Month 2: Data Processing\n'
            'Month 3: Machine Learning, Statistics and Databases\n'
            'Month 4: Project Deployment & Portfolio\n\n'
            'Stack: Python, NumPy, Pandas, Matplotlib, Seaborn, Scikit-learn, SQL, Power BI, Tableau, TensorFlow, '
            'Keras, OpenAI APIs, Prompt Engineering, GitHub, Jupyter, Google Colab'
        ),
    },
    {
        'course_code': 'AKS-PFS',
        'title': 'Full-Stack Development (Python)',
        'duration_text': '4 Months', 'duration_weeks': 16, 'delivery_mode': 'OFFLINE',
        'description': (
            'Intensive, hands-on program to become a job-ready Full Stack Developer. Python backend development, '
            'modern frontend frameworks and real-world deployment through project-based learning: scalable '
            'applications, APIs, mentorship and live labs. 6+ real-world projects. Career support: resume, portfolio, '
            'mock interviews, placement support.'
        ),
        'syllabus': (
            'Month 1: Foundations\n'
            'Month 2: Backend Development\n'
            'Month 3: Frontend Development\n'
            'Month 4: Advanced & Deployment\n\n'
            'Stack: Python, Django, Django REST Framework, React, JavaScript, HTML, CSS, PostgreSQL, Git, GitHub, '
            'REST API, JWT Authentication'
        ),
    },
    {
        'course_code': 'AKS-DA_BI',
        'title': 'Data Analytics & Business Intelligence',
        'duration_text': '4 Months', 'duration_weeks': 16, 'delivery_mode': 'HYBRID',
        'description': (
            'Master data analytics with Excel, SQL, Python and BI tools through a hands-on, project-driven program. '
            'Covers the complete analytics workflow from data collection and cleaning to visualization and predictive '
            'modeling, with real-world datasets and multiple portfolio projects. 8+ capstone projects. '
            'Career support: resume + placement assistance.'
        ),
        'syllabus': (
            'Month 1: Foundations of Data Analytics\n'
            'Month 2: Data Cleaning & SQL\n'
            'Month 3: Python for Data Analysis\n'
            'Month 4: Visualization & Projects\n\n'
            'Stack: Excel, SQL, Python, Pandas, Power BI, Tableau, Alteryx'
        ),
    },
    {
        'course_code': 'AKS-TOA',
        'title': 'Tally Office Automation',
        'duration_text': '3 Months', 'duration_weeks': 12, 'delivery_mode': 'HYBRID',
        'description': (
            'Office productivity and administrative skills through Tally Education\'s industry-oriented curriculum: '
            'Microsoft Word, Excel, PowerPoint, Outlook, Access and other MS Office applications, professional '
            'documentation, spreadsheets, presentations, email management, business communication and office '
            'management. Prepares for roles such as Office Administrator, Administrative Assistant, Data Entry '
            'Operator and Back Office Executive. 3 projects.'
        ),
        'syllabus': 'Month 1: Foundations\n\nStack: Excel, PowerPoint, Word',
    },
    {
        'course_code': 'AKS-TPA',
        'title': 'Tally Professional Accounting with GST (FYUGP 2 Credit)',
        'duration_text': '6 Months', 'duration_weeks': 26, 'delivery_mode': 'HYBRID',
        'description': (
            'Job-oriented program taking you from accounting principles to advanced tax compliance through practical '
            'implementation, real-world billing scenarios and expert practitioner mentorship. 10 practical case '
            'studies. Career support: internship + placement assistance + resume support.'
        ),
        'syllabus': (
            'Month 1: Accounting Foundations\n'
            'Month 2: Tally Prime Fundamentals\n'
            'Month 3: GST & Taxation\n'
            'Month 4: Advanced Accounting\n'
            'Month 5: Excel for Accounting\n'
            'Month 6: Practical Training & Career Prep\n\n'
            'Stack: Tally Prime, GST Portal, Zoho Books, MS Excel, GST Filing, Financial Reporting, Bank '
            'Reconciliation, Inventory Management, Invoice Management, Ledger Management'
        ),
    },
    {
        'course_code': 'AKS-ZBA',
        'title': 'Zoho Books & Business Automation',
        'duration_text': '6 Months', 'duration_weeks': 26, 'delivery_mode': 'OFFLINE',
        'description': (
            'Upskilling program taking you from accounting principles to advanced cloud tax compliance through '
            'practical implementation, real-world billing scenarios and expert practitioner mentorship. 10+ real '
            'business cases. Career support: mentorship + internship + placement support.'
        ),
        'syllabus': (
            'Month 1: Accounting & Cloud Basics\n'
            'Month 2: Business Setup & Inventory\n'
            'Month 3: Sales & Purchase Cycle\n'
            'Month 4: Banking & Expenses\n'
            'Month 5: GST, Taxation & Automation\n'
            'Month 6: Reporting & Real Projects\n\n'
            'Stack: Zoho Books, MS Excel, GST Portal, TDS Filing, Zoho CRM, Zoho Analytics, Cloud Accounting, '
            'Financial Reporting'
        ),
    },
    {
        'course_code': 'AKS-ZCNPE',
        'title': 'Certified Network Pentesting Expert (ZCNPE)',
        'duration_text': '4–6 Months', 'duration_weeks': 26, 'delivery_mode': 'HYBRID',
        'description': (
            'Enterprise network penetration testing, Active Directory exploitation, Cisco infrastructure security, '
            'wireless security auditing, internal network pivoting, Kerberos attacks, domain takeovers and '
            'professional security reporting. 60+ network & Active Directory labs + 1 enterprise AD audit capstone. '
            'Career support: resume, portfolio, interview preparation & placement assistance.'
        ),
        'syllabus': (
            'Month 1: Security Foundations & Networking\n'
            'Month 2: Linux, Windows & Protocol Security\n'
            'Month 3: Reconnaissance & Network Pentesting\n'
            'Month 4: Active Directory Security\n'
            'Month 5: Wireless Security & Network Pivoting\n'
            'Month 6: Defense, Reporting & Enterprise Capstone\n\n'
            'Stack: Linux, Windows Server, Active Directory, Kerberos, LDAP, SMB, DNS, Cisco Networking, Wireshark, '
            'BloodHound, Kali Linux, Nmap, Metasploit, Network Pivoting, Wireless Security (WPA2/WPA3), CVSS'
        ),
    },
    {
        'course_code': 'AKS-ZCAPE',
        'title': 'Certified Android Pentesting Expert (ZCAPE)',
        'duration_text': '4–6 Months', 'duration_weeks': 26, 'delivery_mode': 'HYBRID',
        'description': (
            'Android application security, reverse engineering, APK auditing, dynamic analysis, mobile vulnerability '
            'assessment, Frida instrumentation, OWASP Mobile Top 10 and professional mobile security reporting. '
            '30+ APK labs + 1 mobile security capstone. Career support: interview preparation, resume building & '
            'placement assistance.'
        ),
        'syllabus': (
            'Module 1: Mobile Security Fundamentals\n'
            'Module 2: Android Architecture & Security Model\n'
            'Module 3: Android Application Analysis\n'
            'Module 4: Mobile Vulnerability Assessment\n'
            'Module 5: Reverse Engineering & Dynamic Testing\n'
            'Module 6: Practical Assessments & Capstone\n\n'
            'Stack: Android Studio, ADB, APKTool, Dex2Jar, JADX, Frida, MobSF, OWASP Mobile Top 10, Static & Dynamic '
            'Analysis (SAST/DAST), CVSS, Mobile Threat Modeling'
        ),
    },
    {
        'course_code': 'AKS-ZCWPE',
        'title': 'Certified Web Application Pentesting Expert (ZCWPE)',
        'duration_text': '4–6 Months', 'duration_weeks': 26, 'delivery_mode': 'HYBRID',
        'description': (
            'Modern web application penetration testing: OWASP Top 10, Burp Suite Professional, API security, JWT '
            'tampering, SQL injection, XSS, SSTI, SSRF, business logic flaws, access control vulnerabilities and '
            'advanced web exploitation. 50+ PortSwigger labs + 1 capstone web audit. Career support: resume, '
            'portfolio, interview & placement assistance.'
        ),
        'syllabus': (
            'Month 1: Security Foundations & Web Architecture\n'
            'Month 2: Reconnaissance & Burp Suite Mastery\n'
            'Month 3: Access Control & Authentication Security\n'
            'Month 4: Injection Attacks & XSS\n'
            'Month 5: Advanced Web Exploitation\n'
            'Month 6: Reporting, Portfolio & Capstone\n\n'
            'Stack: Linux, HTTP/HTTPS, DNS, TLS, OWASP, Burp Suite Professional, OWASP ZAP, Postman, JWT Tool, SQLMap, '
            'Gobuster, PortSwigger Labs, REST APIs, SSRF, IDOR, Request Smuggling, Web Cache Poisoning, CVSS, OSINT'
        ),
    },
]


# Added from the owner's list on 18 Nov 2026. No details yet: the Director fills them in the app.
# These are only created when missing; re-running never overwrites edits made in the app.
CREATE_ONLY = [
    {'course_code': 'AKS-TP', 'title': 'Tally Prime', 'program_type': 'COURSE'},
    {'course_code': 'AKS-TC', 'title': 'Tally Comprehensive', 'program_type': 'COURSE'},
    {'course_code': 'AKS-SAP_FICO', 'title': 'SAP FICO (Finance & Controlling)', 'program_type': 'COURSE'},
    {'course_code': 'AKS-INT-AI_ML', 'title': 'AI ML Internship', 'program_type': 'INTERNSHIP', 'delivery_mode': 'HYBRID'},
    {'course_code': 'AKS-INT-PFS', 'title': 'Python Full Stack Internship', 'program_type': 'INTERNSHIP', 'delivery_mode': 'HYBRID'},
]


class Command(BaseCommand):
    help = 'Add/update AgenticX courses from the website; optionally remove the demo courses.'

    def add_arguments(self, parser):
        parser.add_argument('--remove-demo', action='store_true',
                            help='Delete demo courses AGX-CRS-DS / AGX-CRS-GENAI and their batches, classes and students.')

    @transaction.atomic
    def handle(self, *args, **options):
        added = updated = 0
        for data in COURSES:
            values = {'program_type': 'COURSE', 'status': 'ACTIVE', **data}
            code = values.pop('course_code')
            _, created = Course.objects.update_or_create(course_code=code, defaults=values)
            added += created
            updated += not created
        self.stdout.write(self.style.SUCCESS(f'Courses: {added} added, {updated} updated.'))

        new = 0
        for data in CREATE_ONLY:
            values = {'status': 'ACTIVE', **data}
            code = values.pop('course_code')
            _, created = Course.objects.get_or_create(course_code=code, defaults=values)
            new += created
        self.stdout.write(self.style.SUCCESS(f'Extra courses/internships: {new} added, {len(CREATE_ONLY) - new} already present.'))

        if options['remove_demo']:
            demo = Course.objects.filter(course_code__in=DEMO_CODES)
            batches = Batch.objects.filter(course__in=demo)
            n_batches = batches.count()
            batches.delete()  # also removes their classes and students
            n_courses = demo.count()
            demo.delete()
            self.stdout.write(self.style.SUCCESS(f'Demo data removed: {n_courses} course(s), {n_batches} batch(es).'))
