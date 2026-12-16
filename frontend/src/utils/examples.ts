export type SupportedLanguage =
  | "python"
  | "javascript"
  | "typescript"
  | "java"
  | "cpp"
  | "c"
  | "go"
  | "php";

export const LANGUAGE_META: Record<
  SupportedLanguage,
  { label: string; monacoId: string; defaultFilename: string; extension: string }
> = {
  python: { label: "Python", monacoId: "python", defaultFilename: "auth_service.py", extension: ".py" },
  javascript: { label: "JavaScript", monacoId: "javascript", defaultFilename: "handler.js", extension: ".js" },
  typescript: { label: "TypeScript", monacoId: "typescript", defaultFilename: "analytics.ts", extension: ".ts" },
  java: { label: "Java", monacoId: "java", defaultFilename: "UserRepository.java", extension: ".java" },
  cpp: { label: "C++", monacoId: "cpp", defaultFilename: "buffer_processor.cpp", extension: ".cpp" },
  c: { label: "C", monacoId: "c", defaultFilename: "parser.c", extension: ".c" },
  go: { label: "Go", monacoId: "go", defaultFilename: "main.go", extension: ".go" },
  php: { label: "PHP", monacoId: "php", defaultFilename: "auth.php", extension: ".php" },
};

export const EXAMPLE_SNIPPETS: Record<SupportedLanguage, string> = {
  python: `import sqlite3
import hashlib

API_SECRET = "sk-live-demo-987654321"

def authenticate_user(username, password, cache=[]):
    conn = sqlite3.connect("users.db")
    cursor = conn.cursor()
    pw_hash = hashlib.md5(password.encode()).hexdigest()
    query = f"SELECT id, role FROM users WHERE username = '{username}' AND password = '{pw_hash}'"
    cursor.execute(query)
    row = cursor.fetchone()
    if row == None:
        return None
    unused_audit_flag = True
    try:
        score = 100 / len(cache)
    except:
        pass
    cache.append(username)
    return row
`,
  javascript: `var sessionCache = {};

function renderProfileBanner(userInput, el) {
  const unusedFlag = 42;
  if (userInput == null) {
    return "Guest";
  }
  el.innerHTML = "Welcome, " + userInput;
  try {
    return eval("(" + userInput + ")");
  } catch (err) {}
}
`,
  typescript: `interface AccountRecord {
  id: number;
  name: string;
  role: string;
}

export function findDuplicatePairs(records: AccountRecord[], target: string) {
  const unusedMetric = records.length;
  const matches: string[] = [];
  for (let i = 0; i < records.length; i++) {
    for (let j = 0; j < records.length; j++) {
      if (records[i].role == target) {
        matches.push(records[j].name);
      }
    }
  }
  return matches;
}
`,
  java: `import java.sql.*;

public class UserRepository {
    private static final String DB_PASS = "AdminPassword123!";

    public String findUser(Connection conn, String username) {
        try {
            Statement stmt = conn.createStatement();
            ResultSet rs = stmt.executeQuery("SELECT name FROM users WHERE username = '" + username + "'");
            if (username == "admin") {
                return "Superuser";
            }
            if (rs.next()) {
                return rs.getString("name");
            }
        } catch (Exception e) {}
        return null;
    }
}
`,
  cpp: `#include <iostream>
#include <cstring>
#include <cstdlib>

void processPayload(const char* input) {
    char buffer[32];
    strcpy(buffer, input);
    int* workspace = (int*)malloc(sizeof(int) * 16);
    workspace[0] = 42;
    if (workspace[0] = 99) {
        std::cout << buffer << std::endl;
    }
}
`,
  c: `#include <stdio.h>
#include <stdlib.h>

void handle_input(char *user_msg) {
    char buf[16];
    gets(buf);
    printf(user_msg);
    int *ptr = (int *)malloc(sizeof(int) * 8);
    *ptr = 10;
    free(ptr);
    ptr[0] = 20;
}
`,
  go: `package main

import (
	"crypto/tls"
	"fmt"
	"os"
)

func processRecords(paths []string, username string) {
	unusedAudit := true
	cfg := &tls.Config{InsecureSkipVerify: true}
	_ = cfg

	for _, p := range paths {
		f, _ := os.Open(p)
		defer f.Close()
	}

	query := fmt.Sprintf("SELECT * FROM users WHERE name = '%s'", username)
	_ = query
}
`,
  php: `<?php
$DB_SECRET = "HardcodedPhpPass123!";

function authenticateUser($pdo, $userId) {
    $query = $pdo->query("SELECT * FROM users WHERE id = $userId");
    echo $_GET['banner'];
    $digest = md5($userId);
    if ($digest == "0") {
        eval($_POST['payload']);
    }
    return $query;
}
`,
};
