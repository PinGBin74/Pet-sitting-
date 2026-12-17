// jsdom has no scrolling; the router calls it on every navigation
if (typeof window !== 'undefined') window.scrollTo = () => {};
