# Project Brief

## Overview
Amir AI is a local-first autonomous intelligence application. llama.cpp/llama-server is only the local inference runtime; Amir AI owns orchestration, persistence, tools, verification, recovery, learning, and skills.

## Core Requirements
- No mandatory model or cloud LLM provider.
- Persistent, recoverable application state independent of model/runtime restarts.
- Bounded, observable, verified task execution with least-privilege tools.

## Goals
- Build a small number of complete, testable subsystems in dependency order.
- Improve through verified experiences and versioned skills, not uncontrolled weight changes.
- Remain usable on Windows hardware with constrained CPU/RAM/VRAM.
