<script setup>
// The three sections, in the header on a wide screen and at the bottom on a phone
import { useRoute } from 'vue-router';

const route = useRoute();
const SECTIONS = [
    { name: 'search', label: 'Найти' },
    { name: 'bookings', label: 'Мои брони' },
    { name: 'pets', label: 'Питомцы' },
];
</script>

<template>
    <nav aria-label="Разделы">
        <RouterLink
            v-for="section in SECTIONS"
            :key="section.name"
            v-slot="{ href, navigate }"
            :to="{ name: section.name }"
            custom
        >
            <a
                :href="href"
                :aria-current="route.meta.section === section.name ? 'page' : undefined"
                @click="navigate"
                >{{ section.label }}</a
            >
        </RouterLink>
    </nav>
</template>
