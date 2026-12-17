<template>
    <main id="main" class="page" tabindex="-1">
        <div class="lead-empty">
            <h1 class="h2">Такой страницы нет</h1>
            <p>Ссылка устарела или в ней опечатка.</p>
            <RouterLink class="btn" :to="{ name: 'search' }">Найти передержку</RouterLink>
        </div>
    </main>
</template>
