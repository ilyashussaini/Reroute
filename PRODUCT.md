# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Portfolio reviewers need to understand how a cancellation changes passenger journeys. Engineers evaluating the project need to trace the allocation back to flight schedules, available recovery seats and solver status.

## Product purpose

Explore the six existing disruption scenarios, run recovery against the same inputs, and inspect the trade-off between passengers recovered and total arrival delay.

## Constraints

The December 2022 BTS replay uses recorded schedules and final disruption flags. Demand, recovery seats and eligibility are synthetic. The FastAPI backend owns routing, allocation and validation. The dashboard must work on keyboard, desktop and mobile without external map services.
