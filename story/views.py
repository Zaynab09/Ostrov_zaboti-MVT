from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from core.i18n import tr
from core.utils import DeletePageMixin, FormPageMixin, OwnerMixin, admin_required, go_back, is_admin, post_action
from .forms import CommentForm, StoryFilter, StoryForm
from .models import Story


def visible_stories(user):
    rows = Story.objects.select_related('author', 'animal').annotate(
        likes_total=Count('likes', distinct=True), comments_total=Count('comments', distinct=True))
    if is_admin(user):
        return rows
    return rows.filter(Q(is_approved=True) | Q(author=user)) if user.is_authenticated else rows.filter(is_approved=True)


class StoryList(ListView):
    template_name = 'story/stories.html'
    context_object_name = 'stories'
    paginate_by = 9
    mine = False

    def get_queryset(self):
        rows = visible_stories(self.request.user)
        if self.mine:
            rows = rows.filter(author=self.request.user)
        elif not is_admin(self.request.user):
            rows = rows.filter(is_approved=True)
        rows = rows.order_by('-created_at', '-pk')
        if self.request.GET.get('animal', '').isdecimal():
            rows = rows.filter(animal_id=self.request.GET['animal'])
        if query := self.request.GET.get('q', '').strip().casefold():
            rows = [s for s in rows if query in f'{s.title} {s.content}'.casefold()]
        return rows

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter=StoryFilter(self.request.GET), mine=self.mine, **kwargs)


my_stories = login_required(StoryList.as_view(mine=True))


def story(request, pk):
    row = get_object_or_404(visible_stories(request.user), pk=pk)
    form = CommentForm(request.POST or None)
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect_to_login(request.path)
        if form.is_valid():
            form.instance.story, form.instance.author = row, request.user
            form.save()
            return redirect(reverse('story', args=[pk]) + '#comments')
    user = request.user
    return render(request, 'story/story.html', {
        'story': row, 'form': form, 'comments': row.comments.select_related('author'),
        'is_liked': user.is_authenticated and row.likes.filter(pk=user.pk).exists(),
        'can_edit': is_admin(user) or row.author_id == user.pk})


class StoryFormMixin(FormPageMixin):
    model = Story
    form_class = StoryForm
    back = 'stories'

    def get_success_url(self):
        return reverse('story', args=[self.object.pk])


class StoryCreate(StoryFormMixin, CreateView):
    title = 'Рассказать историю'
    submit = 'Опубликовать'

    def form_valid(self, form):
        form.instance.author = self.request.user
        return super().form_valid(form)


class StoryUpdate(StoryFormMixin, OwnerMixin, UpdateView):
    title = 'Редактировать историю'


class StoryDelete(DeletePageMixin, OwnerMixin, DeleteView):
    model = Story
    back = 'stories'
    success_url = reverse_lazy('stories')


@post_action
def like(request, pk):
    row = get_object_or_404(visible_stories(request.user), pk=pk)
    if row.likes.filter(pk=request.user.pk).exists():
        row.likes.remove(request.user)
    else:
        row.likes.add(request.user)
    return go_back(request, 'story', pk)


@require_POST
@admin_required
def moderate(request, pk):
    row = get_object_or_404(Story, pk=pk)
    row.is_approved = not row.is_approved
    row.save(update_fields=['is_approved'])
    messages.success(request, tr('История опубликована') if row.is_approved else tr('История скрыта'))
    return redirect('story', pk)
