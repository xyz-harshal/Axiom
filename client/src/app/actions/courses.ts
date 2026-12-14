"use server";

import { sql } from "@vercel/postgres";
import { cookies } from "next/headers";
import { verify } from "jsonwebtoken";

// ── Auth Helper ───────────────────────────────────────────

async function getUserId(): Promise<number | null> {
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value;
  if (!token || !process.env.JWT_SECRET) return null;
  try {
    const decoded = verify(token, process.env.JWT_SECRET) as { userId: number };
    return decoded.userId;
  } catch {
    return null;
  }
}

// ── Schema Bootstrap ──────────────────────────────────────

async function createCoursesTable(): Promise<void> {
  await sql`
    CREATE TABLE IF NOT EXISTS courses (
      task_id UUID PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
      user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      content JSONB NOT NULL,
      created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
    )
  `;
}

// ── Actions ───────────────────────────────────────────────

export async function saveCourseAction(
  taskId: string,
  content: any,
): Promise<{ success?: boolean; error?: string }> {
  const userId = await getUserId();
  if (!userId) return { error: "Unauthorized" };

  try {
    await createCoursesTable();
    await sql`
      INSERT INTO courses (task_id, user_id, content)
      VALUES (${taskId}, ${userId}, ${JSON.stringify(content)}::jsonb)
      ON CONFLICT (task_id) DO UPDATE SET
        content = EXCLUDED.content,
        created_at = CURRENT_TIMESTAMP
    `;
    return { success: true };
  } catch (err) {
    console.error("[saveCourseAction] Error:", err);
    return { error: "Failed to persist course." };
  }
}

export async function getCourseAction(taskId: string): Promise<{
  courseData?: any | null;
  error?: string;
}> {
  const userId = await getUserId();
  if (!userId) return { error: "Unauthorized" };

  try {
    await createCoursesTable();
    const result = await sql`SELECT content FROM courses WHERE user_id = ${userId} AND task_id = ${taskId} LIMIT 1`;
      
    if (result.rows.length === 0) return { courseData: null };
    return {
      courseData: result.rows[0].content,
    };
  } catch (err) {
    console.error("[getCourseAction] Error:", err);
    return { error: "Failed to fetch course." };
  }
}
