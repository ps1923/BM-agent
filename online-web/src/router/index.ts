import { createRouter, createWebHashHistory } from 'vue-router'
import { user } from '../session'
import StudentList from '../views/StudentList.vue'
import TeacherPublication from '../views/TeacherPublication.vue'
import ProjectWorkbench from '../views/ProjectWorkbench.vue'
import TreeCanvas from '../views/TreeCanvas.vue'
export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path:'/', redirect: () => user.value?.role === 'teacher' ? '/teacher' : '/student' },
    { path:'/student', component:StudentList, meta:{role:'student'} },
    { path:'/tree/:projectId', component:TreeCanvas, meta:{role:'student'} },
    { path:'/teacher', component:TeacherPublication, meta:{role:'teacher'} },
    { path:'/work/:projectId/:key', component:ProjectWorkbench, meta:{role:'student'} },
  ],
})
router.beforeEach(to => {
  if (user.value && to.meta.role && to.meta.role !== user.value.role)
    return user.value.role === 'teacher' ? '/teacher' : '/student'
  return true
})

