"""Errors as RFC 9457 problem details (studioapps.common.problems)."""

from __future__ import annotations

import logging

from studioapps.common.problems import ProblemError, Problems, not_found

__all__ = ["ProblemError", "install", "not_found", "problem_response", "problems"]

problems = Problems("https://mailstudio.email/problems/", logging.getLogger("studioapps.campaign"))
install = problems.install
problem_response = problems.response
