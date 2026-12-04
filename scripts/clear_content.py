from src.autonomedia.core.database import get_pool


def main():
    pool = get_pool()
    pool.execute('DELETE FROM ideas')
    pool.commit()


if __name__ == '__main__':
    main()
