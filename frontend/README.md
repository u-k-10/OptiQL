# OptiQL Studio ⚡

The official interactive web interface for **AI SQL Optimizer**, providing developer-centric query analysis, AST rewrite visual diffs, index recommendations, and database execution plan diagnostics.

## Features

- **Query & DDL Workspace**: Syntax-highlighted SQL editor supporting multiple dialects (PostgreSQL, MySQL, SQLite, Snowflake, BigQuery).
- **Interactive Performance Score**: Cost assessment, performance score metrics, and risk tiering.
- **Categorized Issue Explorer**: Anti-pattern warnings and actionable remediation tips.
- **Side-by-Side AST Diff**: Visual original vs. optimized SQL comparisons.
- **Index Suggestions**: Copy-ready DDL for missing B-Tree, functional, and GIN trigram indexes.
- **Execution Plan Visualization**: Tree explorer for PostgreSQL query execution plans.
- **Performance Analytics**: Radar & bar charts visualizing I/O, CPU, and buffer cache metrics.

## Development

```bash
npm install
npm run dev
```

The development server will start at `http://localhost:5173`.

## Production Build

```bash
npm run build
npm run preview
```

## Tech Stack

- [TanStack Start](https://tanstack.com/start) & [TanStack Router](https://tanstack.com/router)
- [React 19](https://react.dev)
- [Tailwind CSS v4](https://tailwindcss.com)
- [Radix UI](https://www.radix-ui.com) & [Lucide Icons](https://lucide.dev)
- [Recharts](https://recharts.org)
