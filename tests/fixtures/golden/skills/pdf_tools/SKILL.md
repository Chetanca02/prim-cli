---
name: pdf-tools
type: skill
version: 1.2.0
description: Extract text and tables from PDF files.
allowed-tools: [read, grep, bash]
triggers: ["extract text from PDF", "pdf extraction"]
---
# PDF Tools

## When to use

Use this skill when an agent needs to extract text and tables from PDF files.

## Steps

1. Use the `read` tool to locate the PDF file.
2. Use `grep` to search for text patterns within the PDF.
3. Use `bash` to call external PDF extraction utilities if needed.
