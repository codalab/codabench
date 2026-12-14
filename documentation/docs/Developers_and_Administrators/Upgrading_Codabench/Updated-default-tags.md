!!! note "This intervention is needed when upgrading from a version lower than [v1.39.0](https://github.com/codalab/codabench/releases/tag/v1.39.0)"

After the upgrade, run `init_tags` to add the new default tags to the database without affecting existing tag assignments:

```sh
docker compose exec django ./manage.py init_tags
```

Note that `Astronomy` was removed from the default taxonomy; existing instances with it keep it unless you migrate or remove it manually.

More information on how to manage tags can be found in [Tag Management](../Administrative_Procedures/Tag-Management.md).
