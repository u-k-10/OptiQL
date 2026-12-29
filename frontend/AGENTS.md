# OptiQL Studio Engineering Guidelines

Guidelines and architecture principles for building and maintaining the OptiQL Studio frontend:

- **State Management & Data Fetching**: Powered by `@tanstack/react-query` and `@tanstack/react-router`.
- **Styling**: Modern utility-first Tailwind CSS v4 styling with dark theme support and Radix UI primitives.
- **Components**: Component hierarchy organized under `src/components/queryforge/` for domain-specific query analysis views and `src/components/ui/` for core design system components.
- **Production Build**: Built with Vite and TanStack Start for optimized SSR and client-side hydration.

