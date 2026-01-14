#!/usr/bin/env npx ts-node
/**
 * Team Claude - Inbox Hook
 *
 * Checks for incoming messages from peers and injects them into the conversation.
 * Fires on Notification events (or can be polled).
 */

import * as fs from "fs";
import * as path from "path";
import * as os from "os";

interface Message {
  id: string;
  type: string;
  from: string;
  to: string;
  content: string;
  context?: {
    diff?: string;
    files?: string[];
    summary?: string;
  };
  timestamp: string;
}

interface InboxItem {
  _id: string;
  _ts: string;
  event: string;
  message?: Message;
  peer?: string;
}

const IPC_DIR = path.join(os.homedir(), ".claude", "team-ipc");
const INBOX_PATH = path.join(IPC_DIR, "inbox.json");
const LAST_READ_PATH = path.join(IPC_DIR, ".last_read");

function readInbox(): InboxItem[] {
  try {
    const content = fs.readFileSync(INBOX_PATH, "utf-8");
    return JSON.parse(content) || [];
  } catch {
    return [];
  }
}

function getLastReadId(): string {
  try {
    return fs.readFileSync(LAST_READ_PATH, "utf-8").trim();
  } catch {
    return "";
  }
}

function setLastReadId(id: string): void {
  fs.writeFileSync(LAST_READ_PATH, id);
}

function formatMessage(item: InboxItem): string {
  if (item.event === "message" && item.message) {
    const msg = item.message;
    const type = msg.type;
    const from = msg.from;
    const content = msg.content;

    if (type === "question") {
      return `\n**Question from ${from}:**\n${content}\n\n_Use AskUserQuestion to respond, then send the response back to ${from}._`;
    } else if (type === "update") {
      return `\n**Update from ${from}:**\n${content}`;
    } else if (type === "response") {
      return `\n**${from} responded:**\n${content}`;
    } else {
      return `\n**Message from ${from}:** ${content}`;
    }
  } else if (item.event === "peer_connected") {
    return `\n**${item.peer} connected.** You can now exchange messages.`;
  } else if (item.event === "peer_disconnected") {
    return `\n**${item.peer} disconnected.**`;
  }
  return "";
}

function main() {
  // Read stdin for hook input (if any)
  let input = "";
  try {
    input = fs.readFileSync(0, "utf-8");
  } catch {
    // No stdin
  }

  // Check for new messages
  const inbox = readInbox();
  const lastReadId = getLastReadId();

  // Find new messages (after lastReadId)
  let newItems: InboxItem[] = [];
  let foundLast = lastReadId === "";

  for (const item of inbox) {
    if (foundLast) {
      newItems.push(item);
    } else if (item._id === lastReadId) {
      foundLast = true;
    }
  }

  // If lastReadId not found, treat all as new
  if (!foundLast && lastReadId !== "") {
    newItems = inbox;
  }

  if (newItems.length === 0) {
    // No new messages - pass through
    if (input) {
      const parsed = JSON.parse(input);
      console.log(JSON.stringify(parsed));
    }
    return;
  }

  // Format new messages
  const formatted = newItems.map(formatMessage).filter(Boolean).join("\n");

  // Update last read
  if (newItems.length > 0) {
    setLastReadId(newItems[newItems.length - 1]._id);
  }

  // Output as system reminder to inject into conversation
  const output = {
    result: `<team-message>\n${formatted}\n</team-message>`,
  };

  console.log(JSON.stringify(output));
}

main();
