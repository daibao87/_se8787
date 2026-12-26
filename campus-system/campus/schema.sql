CREATE TABLE departments (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    -- 畢業學分門檻；通識中心沒有學生，填 0
    need_required INTEGER NOT NULL DEFAULT 0,
    need_elective INTEGER NOT NULL DEFAULT 0,
    need_general INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    account TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'admin')),
    password_hash TEXT NOT NULL,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    session_version INTEGER NOT NULL DEFAULT 1,  -- 加 1 就會讓所有已登入的裝置失效
    active INTEGER NOT NULL DEFAULT 1,
    department_id INTEGER REFERENCES departments(id),
    admission_year INTEGER,                      -- 學生：入學學年度
    advisor_id INTEGER REFERENCES users(id),     -- 學生：導師
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT ''
);

CREATE TABLE semesters (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    term INTEGER NOT NULL CHECK (term IN (1, 2)),
    is_current INTEGER NOT NULL DEFAULT 0,
    starts_on TEXT,  -- 上課第一天與最後一天，匯出行事曆時使用
    ends_on TEXT,
    enroll_open TEXT,
    enroll_close TEXT,
    min_credits INTEGER NOT NULL DEFAULT 16,
    max_credits INTEGER NOT NULL DEFAULT 25,
    UNIQUE (year, term)
);
CREATE UNIQUE INDEX one_current_semester ON semesters(is_current) WHERE is_current = 1;

CREATE TABLE courses (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    credits INTEGER NOT NULL CHECK (credits BETWEEN 0 AND 10),
    department_id INTEGER NOT NULL REFERENCES departments(id),
    category TEXT NOT NULL CHECK (category IN ('必修', '選修', '通識')),
    prerequisite_id INTEGER REFERENCES courses(id)
);

-- 某門課在某學期的一個開課班
CREATE TABLE sections (
    id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL REFERENCES courses(id),
    semester_id INTEGER NOT NULL REFERENCES semesters(id),
    teacher_id INTEGER NOT NULL REFERENCES users(id),
    room TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    syllabus TEXT NOT NULL DEFAULT '',
    cancelled INTEGER NOT NULL DEFAULT 0,
    grades_submitted_at TEXT  -- 有值代表成績已送出，學生看得到
);

CREATE TABLE section_times (
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    period INTEGER NOT NULL CHECK (period BETWEEN 1 AND 12),
    PRIMARY KEY (section_id, weekday, period)
);

CREATE TABLE enrollments (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    student_id INTEGER NOT NULL REFERENCES users(id),
    score INTEGER CHECK (score BETWEEN 0 AND 100),
    created_at TEXT NOT NULL,
    UNIQUE (section_id, student_id)
);
CREATE INDEX enrollments_by_student ON enrollments(student_id);

CREATE TABLE leaves (
    id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待審核' CHECK (status IN ('待審核', '已核准', '未核准', '已撤回')),
    reviewer_id INTEGER REFERENCES users(id),
    review_note TEXT NOT NULL DEFAULT '',
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE announcements (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    category TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    author_id INTEGER NOT NULL REFERENCES users(id),
    published_at TEXT NOT NULL
);

CREATE TABLE login_failures (
    account TEXT NOT NULL,
    address TEXT NOT NULL,
    at TEXT NOT NULL
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
