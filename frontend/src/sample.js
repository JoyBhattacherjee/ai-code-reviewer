// A small demo diff so the app can be tried without a GitHub PR.
// Hunk headers are computed so the sample is always a valid unified diff.
function file(path, lines, { isNew = false } = {}) {
  const oldCount = isNew ? 0 : lines.filter((l) => l[0] !== "+").length;
  const newCount = lines.filter((l) => l[0] !== "-").length;
  const head = isNew
    ? `diff --git a/${path} b/${path}\nnew file mode 100644\n--- /dev/null\n+++ b/${path}`
    : `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}`;
  return `${head}\n@@ -${isNew ? 0 : 1},${oldCount} +1,${newCount} @@\n${lines.join("\n")}`;
}

export const SAMPLE_DIFF =
  [
    file("app/users.py", [
      " import sqlite3",
      "+import hashlib",
      " ",
      ' DB_PATH = "app.db"',
      " ",
      " ",
      " def get_connection():",
      "     return sqlite3.connect(DB_PATH)",
      " ",
      " ",
      "+def find_user(username):",
      "+    conn = get_connection()",
      `+    cur = conn.execute(f"SELECT id, name, password FROM users WHERE name = '{username}'")`,
      "+    return cur.fetchone()",
      "+",
      "+",
      "+def login(username, password):",
      "+    user = find_user(username)",
      "+    if user and user[2] == hashlib.md5(password.encode()).hexdigest():",
      '+        return {"id": user[0], "name": user[1]}',
      "+    return None",
    ]),
    file(
      "app/config.py",
      [
        "+import os",
        "+",
        '+SECRET_KEY = "super-secret-key-123"',
        '+DEBUG = os.getenv("DEBUG", "true") == "true"',
        '+ADMIN_EMAILS = ["admin@example.com"]',
      ],
      { isNew: true }
    ),
  ].join("\n") + "\n";
