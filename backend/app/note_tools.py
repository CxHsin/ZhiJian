"""Account-scoped tools offered to the chat model."""

import json
from uuid import UUID

from .notes import NoteInput


def function(name, description, properties, required=()):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required),
                "additionalProperties": False,
            },
        },
    }


TEXT = {"type": "string"}
TOOLS = [
    function(
        "list_notes",
        "List the current user's notes, paginated, with titles and IDs.",
        {"offset": {"type": "integer", "minimum": 0}},
    ),
    function(
        "search_notes", "Search note titles and bodies for a keyword.", {"query": TEXT}, ["query"]
    ),
    function(
        "read_note",
        "Read the complete note and its updated_at before updating it.",
        {"note_id": TEXT},
        ["note_id"],
    ),
    function(
        "create_note",
        "Create a note only when explicitly requested by the user.",
        {"title": TEXT, "body": TEXT},
        ["title", "body"],
    ),
    function(
        "update_note",
        "Update a read note. Preserve unrelated content. Requires explicit user request.",
        {"note_id": TEXT, "title": TEXT, "body": TEXT, "expected_updated_at": TEXT},
        ["note_id", "title", "body", "expected_updated_at"],
    ),
]


class NoteTools:
    def __init__(self, app, user, audit):
        self.app, self.user, self.audit = app, user, audit
        self.read_versions = {}
        self.events = []

    def summary(self):
        notes = self.app.state.note_store.list_for_owner(self.user.id)
        drafts = self.app.state.draft_store.list_for_owner(self.user.id)
        return json.dumps(
            {
                "formal_notes": len(notes),
                "pending_image_drafts": sum(d.status == "draft" for d in drafts),
                "recent_notes": [{"id": str(n.id), "title": n.title} for n in notes[:12]],
            },
            ensure_ascii=False,
        )

    def execute(self, name, arguments):
        try:
            result = self._execute(name, arguments)
            self.events.append(
                {
                    "tool": name,
                    "status": "success",
                    "note_id": result.get("id"),
                    "title": result.get("title"),
                }
            )
            return result
        except Exception:
            self.events.append({"tool": name, "status": "failure"})
            return {
                "error": "操作失败：请检查参数、笔记是否存在或是否已被修改。更新前必须读取笔记。"
            }

    def _execute(self, name, args):
        store = self.app.state.note_store
        if name in {"list_notes", "search_notes"}:
            notes = store.list_for_owner(self.user.id)
            offset = args.get("offset", 0)
            if not isinstance(offset, int) or offset < 0:
                raise ValueError("invalid offset")
            if name == "search_notes":
                query = args["query"].strip().casefold()
                if not query:
                    raise ValueError("empty query")
                notes = [n for n in notes if query in (n.title + " " + n.body).casefold()]
            return {
                "total": len(notes),
                "items": [
                    {
                        "id": str(n.id),
                        "title": n.title,
                        "updated_at": n.updated_at.isoformat(),
                        "snippet": n.body[:240],
                    }
                    for n in notes[offset : offset + 30]
                ],
            }
        if name in {"read_note", "update_note"}:
            note = store.get_for_owner(UUID(args["note_id"]), self.user.id)
            if note is None:
                raise ValueError("missing note")
            if name == "read_note":
                self.read_versions[str(note.id)] = note.updated_at.isoformat()
                return {
                    "id": str(note.id),
                    "title": note.title,
                    "body": note.body,
                    "updated_at": note.updated_at.isoformat(),
                }
            if (
                self.read_versions.get(str(note.id)) != args["expected_updated_at"]
                or note.updated_at.isoformat() != args["expected_updated_at"]
            ):
                raise ValueError("read or version mismatch")
            payload = NoteInput(title=args["title"], body=args["body"])
            category = (
                self.app.state.category_store.get_for_owner(note.category_id, self.user.id)
                if note.category_id
                else None
            )
            tags = [
                self.app.state.tag_store.get_for_owner(tag, self.user.id) for tag in note.tag_ids
            ]
            note = store.update_for_owner(
                note.id,
                self.user.id,
                payload,
                category=category,
                tags=[tag for tag in tags if tag],
                organization_provided=True,
            )
        elif name == "create_note":
            note = store.create_for_owner(
                self.user.id, NoteInput(title=args["title"], body=args["body"])
            )
        else:
            raise ValueError("unknown tool")
        self.app.state.semantic_index_store.enqueue(note)
        self.audit(
            actor=self.user,
            action="chat.note.update" if name == "update_note" else "chat.note.create",
            object_id=note.id,
            outcome="success",
        )
        return {
            "id": str(note.id),
            "title": note.title,
            "updated_at": note.updated_at.isoformat(),
            "saved": True,
        }
